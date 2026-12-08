"""Central Time helpers.

DetailWise operates in Urbana, IL, so every appointment date and time is
interpreted as Central Time (America/Chicago), whatever the server's own
time zone is.
"""

import datetime
from zoneinfo import ZoneInfo

CENTRAL = ZoneInfo("America/Chicago")
QUARTER_HOUR = datetime.timedelta(minutes=15)
FIRST_BOOKING_START = datetime.time(8, 0)
LAST_BOOKING_START = datetime.time(19, 0)
# Availability ranges use an exclusive end, so the last start still fits.
BOOKING_WINDOW_END = (
    datetime.datetime.combine(datetime.date.min, LAST_BOOKING_START) + QUARTER_HOUR
).time().isoformat(timespec="minutes")
BOOKING_START_CHOICES = tuple(
    (f"{hour:02d}:{minute:02d}", f"{hour % 12 or 12}:{minute:02d} {'AM' if hour < 12 else 'PM'}")
    for hour in range(FIRST_BOOKING_START.hour, LAST_BOOKING_START.hour + 1)
    for minute in range(0, 60, 15)
    if FIRST_BOOKING_START <= datetime.time(hour, minute) <= LAST_BOOKING_START
)


def is_quarter_hour(time: datetime.time) -> bool:
    return time.minute % 15 == 0 and time.second == 0 and time.microsecond == 0


def is_within_booking_hours(time: datetime.time) -> bool:
    return FIRST_BOOKING_START <= time <= LAST_BOOKING_START


def combine_central(date: datetime.date, time: datetime.time) -> datetime.datetime:
    """Return the appointment as a timezone-aware Central Time datetime.

    For the repeated hour when clocks fall back (e.g. 1:30 AM on the first
    Sunday of November), `fold=0` picks the first occurrence (CDT).
    """
    return datetime.datetime.combine(date, time).replace(tzinfo=CENTRAL, fold=0)


def central_now() -> datetime.datetime:
    """The current moment, expressed in Central Time."""
    from django.utils import timezone

    return timezone.now().astimezone(CENTRAL)


def is_nonexistent_central(date: datetime.date, time: datetime.time) -> bool:
    """True for wall-clock times skipped when clocks spring forward.

    Example: 2:30 AM on the second Sunday of March never happens in Central
    Time. A round trip through UTC changes such a time, which reveals it.
    """
    local = combine_central(date, time)
    round_trip = local.astimezone(datetime.timezone.utc).astimezone(CENTRAL)
    return round_trip.replace(tzinfo=None) != local.replace(tzinfo=None)


def is_past_central(
    date: datetime.date,
    time: datetime.time,
    now: datetime.datetime | None = None,
) -> bool:
    """True if the appointment is at or before `now` (default: current time).

    Compares complete, timezone-aware datetimes, so a same-day time that has
    already passed counts as past.

    Both values are converted to UTC first. Python compares two datetimes that
    share a tzinfo object by wall-clock time alone, which is wrong in the
    repeated fall-back hour: 1:30 AM CDT (06:30 UTC) is earlier than 1:15 AM
    CST (07:15 UTC), even though 1:30 looks later.
    """
    current = now if now is not None else central_now()
    utc = datetime.timezone.utc
    return combine_central(date, time).astimezone(utc) <= current.astimezone(utc)
