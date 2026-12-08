"""Input for the guidance endpoints: service, date and optional time (plan Task 7).

The error messages match the booking form and are fixed text, so they never
echo what the browser sent.
"""

from datetime import timedelta

from django import forms

from bookings.models import Service
from bookings.timeutils import BOOKING_START_CHOICES, BOOKING_WINDOW_END, central_now, is_past_central

PAST_DATE_MESSAGE = "Choose today or a later date (Central Time)."
# Same check and wording as bookings.forms.BookingForm (a test keeps them equal).
PAST_TIME_MESSAGE = "That time has already passed today. Choose a later time (Central Time)."


class ActiveServiceForm(forms.Form):
    service = forms.ModelChoiceField(
        queryset=Service.objects.filter(is_active=True),
        error_messages={
            "required": "Choose a service.",
            "invalid_choice": "Select an available service.",
        },
    )

    def error_dict(self) -> dict:
        """Fixed validation messages, without values from the request."""
        return {field: [str(message) for message in messages]
                for field, messages in self.errors.items()}


class GuidanceRequestForm(ActiveServiceForm):
    date = forms.DateField(
        input_formats=["%Y-%m-%d"],
        error_messages={"required": "Choose a date.", "invalid": "Enter a valid date."},
    )
    time = forms.TimeField(
        required=False,
        input_formats=["%H:%M", "%H:%M:%S", "%H:%M:%S.%f"],
        error_messages={"invalid": "Enter a valid time."},
    )

    def clean_date(self):
        date = self.cleaned_data["date"]
        if date < central_now().date():
            raise forms.ValidationError(PAST_DATE_MESSAGE)
        return date

    def clean(self):
        """A time earlier than now on today's date is rejected, as in the booking form.

        A spring-forward time that does not exist is still accepted here: the
        facts then use daily values only (plan D9). The booking form rejects it on save.
        """
        cleaned = super().clean()
        date, time = cleaned.get("date"), cleaned.get("time")
        if date is not None and time is not None and is_past_central(date, time):
            self.add_error("time", PAST_TIME_MESSAGE)
        return cleaned


class AvailabilityWindowForm(forms.Form):
    date = forms.DateField(input_formats=["%Y-%m-%d"])
    start = forms.ChoiceField(choices=BOOKING_START_CHOICES)
    end = forms.ChoiceField(choices=(*BOOKING_START_CHOICES[1:], (BOOKING_WINDOW_END, BOOKING_WINDOW_END)))


class SuggestionRequestForm(ActiveServiceForm):
    windows = forms.JSONField(error_messages={
        "required": "Choose at least one available range.",
        "invalid": "Enter one or two valid availability ranges.",
    })
    preference = forms.ChoiceField(required=False, choices=(
        ("avoid_rain", "Avoid rain"),
        ("earlier", "Earlier start"),
        ("next_two_hours", "Less rain in the two hours after start"),
    ), error_messages={"invalid_choice": "Choose a supported suggestion preference."})

    def __init__(self, *args, today, **kwargs):
        super().__init__(*args, **kwargs)
        self.today = today

    def clean_windows(self):
        windows = self.cleaned_data["windows"]
        if not isinstance(windows, list) or not 1 <= len(windows) <= 2:
            raise forms.ValidationError("Choose one or two available ranges.")
        cleaned = []
        for item in windows:
            if not isinstance(item, dict) or not all(isinstance(item.get(key), str)
                                                     for key in ("date", "start", "end")):
                raise forms.ValidationError("Enter a date and both time bounds for each range.")
            window = AvailabilityWindowForm(item)
            if not window.is_valid():
                raise forms.ValidationError("Choose a valid date and quarter-hour bounds within booking hours.")
            data = window.cleaned_data
            if not self.today <= data["date"] <= self.today + timedelta(days=6):
                raise forms.ValidationError("Choose a date within the next seven days (Central Time).")
            if data["start"] >= data["end"]:
                raise forms.ValidationError("Each range must end after it starts.")
            cleaned.append(data)
        return cleaned
