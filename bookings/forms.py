from django import forms
from django.utils.dateparse import parse_time

from .models import Booking, Service
from .timeutils import (
    BOOKING_START_CHOICES, BOOKING_WINDOW_END, FIRST_BOOKING_START, LAST_BOOKING_START,
    central_now, is_nonexistent_central, is_past_central, is_quarter_hour, is_within_booking_hours,
)


def _time_value(time):
    return time.isoformat(timespec="minutes" if not (time.second or time.microsecond) else "auto")


class BookingTimeSelect(forms.Select):
    def format_value(self, value):
        if isinstance(value, str):
            try:
                value = parse_time(value)
            except ValueError:
                value = None
        return super().format_value(_time_value(value) if value is not None else None)


class BookingForm(forms.ModelForm):
    """Customer booking form: service, date and time only.

    The customer and price are never taken from the browser; the view sets
    the customer and the model snapshots the price.
    """

    service = forms.ModelChoiceField(
        queryset=Service.objects.filter(is_active=True),
        empty_label="Choose a service",
        error_messages={
            "required": "Choose a service.",
            "invalid_choice": "Select an available service.",
        },
    )

    class Meta:
        model = Booking
        fields = ["service", "date", "time"]
        labels = {"date": "Date", "time": "Time (Central Time)"}
        widgets = {
            "date": forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
            "time": BookingTimeSelect(attrs={
                "data-first-start": FIRST_BOOKING_START.isoformat(timespec="minutes"),
                "data-last-start": LAST_BOOKING_START.isoformat(timespec="minutes"),
                "data-window-end": BOOKING_WINDOW_END,
            }),
        }
        error_messages = {
            "date": {"required": "Choose a date.", "invalid": "Enter a valid date."},
            "time": {"required": "Choose a time.", "invalid": "Enter a valid time."},
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Browser hint only; the real check happens in clean().
        self.fields["date"].widget.attrs["min"] = central_now().date().isoformat()
        time = self.instance.time
        self.saved_appointment = (self.instance.date, time) if self.instance.pk else None
        choices = [("", "Choose a time"), *BOOKING_START_CHOICES]
        if self.saved_appointment and time is not None and (
            not is_quarter_hour(time) or not is_within_booking_hours(time)
        ):
            value = _time_value(time)
            clock, period = time.strftime("%I:%M %p").lstrip("0").split()
            if time.second or time.microsecond:
                clock += value[5:]
            choices.insert(1, (value, f"{clock} {period} (saved time)"))
        self.fields["time"].widget.choices = choices

    def clean(self):
        cleaned = super().clean()
        date, time = cleaned.get("date"), cleaned.get("time")
        if date is None or time is None:
            return cleaned

        now = central_now()
        if date < now.date():
            self.add_error("date", "Choose today or a later date (Central Time).")
        elif is_nonexistent_central(date, time):
            self.add_error(
                "time",
                "That time does not exist on this date because clocks move forward "
                "for daylight saving time. Choose another time.",
            )
        elif is_past_central(date, time, now=now):
            self.add_error(
                "time",
                "That time has already passed today. Choose a later time (Central Time).",
            )
        elif (date, time) != self.saved_appointment:
            if not is_within_booking_hours(time):
                self.add_error("time", "Choose a start between 8:00 AM and 7:00 PM (Central Time).")
            elif not is_quarter_hour(time):
                self.add_error("time", "Choose a start on the quarter hour (minutes 00, 15, 30 or 45).")
        return cleaned
