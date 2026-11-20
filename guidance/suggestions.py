"""Compare eligible quarter-hour starts from one validated forecast snapshot."""

from dataclasses import dataclass
from datetime import datetime, time, timedelta, timezone

from bookings.timeutils import CENTRAL, QUARTER_HOUR, combine_central, is_nonexistent_central, is_past_central
from guidance import classify, llm, weather
from guidance.facts import OutOfRange, WeatherFacts, build_facts, hourly_rain_chance


@dataclass(frozen=True)
class Candidate:
    starts_at: datetime
    window: dict
    facts: WeatherFacts
    rain: int
    two_hour_rain: int | None
    cautions: tuple[str, ...]

    @property
    def rain_band(self):
        return classify.RAIN_LEVELS.index(classify.rain_level(self.rain))


def _eligible_starts(windows, now):
    starts = {}
    for window in windows:
        day = window["date"]
        start = datetime.combine(day, time.fromisoformat(window["start"]))
        end = (datetime.combine(day + timedelta(days=1), time.min) if window["end"] == "24:00"
               else datetime.combine(day, time.fromisoformat(window["end"])))
        while start < end:
            clock = start.time()
            if not is_nonexistent_central(day, clock) and not is_past_central(day, clock, now):
                starts.setdefault(start, window)
            start += QUARTER_HOUR
    return starts


def _next_two_hours(hourly, starts_at, start_rain):
    end = starts_at + timedelta(hours=2)
    hour = starts_at.replace(minute=0) + timedelta(hours=1)
    highest = start_rain
    while hour < end:
        if not _has_unambiguous_hour(hour):
            return None
        local = hour.astimezone(CENTRAL)
        rain = hourly_rain_chance(hourly, local.date(), local.time())
        if rain is None:
            return None
        highest = max(highest, rain)
        hour += timedelta(hours=1)
    return highest


def _has_unambiguous_hour(starts_at):
    # Naive hourly forecast stamps cannot identify the skipped or repeated interval.
    hour = starts_at.replace(minute=0)
    start = hour.astimezone(CENTRAL)
    end = (hour + timedelta(hours=1)).astimezone(CENTRAL)
    return start.utcoffset() == end.utcoffset()


def _rank(candidate, preference, interior_default):
    if interior_default:
        return (candidate.starts_at,)
    if preference == "earlier":
        return (candidate.rain_band, candidate.starts_at)
    return (candidate.rain, len(candidate.cautions), candidate.starts_at)


def _choose(candidates):
    if not candidates:
        return []
    first, *rest = candidates
    second = next((item for item in rest if item.facts.date != first.facts.date), None)
    if second is None:
        second = next((item for item in rest
                       if abs(item.starts_at - first.starts_at) >= timedelta(hours=1)), None)
    return [first] if second is None else [first, second]


def get_candidates(service, windows, preference, now):
    starts = _eligible_starts(windows, now)
    if not starts:
        return []
    try:
        snapshot = weather.fetch_forecast()
    except weather.WeatherUnavailable:
        return []

    candidates = []
    for local_start, window in starts.items():
        day, clock = local_start.date(), local_start.time()
        try:
            facts = build_facts(snapshot, service, day, clock, today=now.date())
        except (OutOfRange, weather.WeatherUnavailable):
            continue
        rain = facts.appt_rain_chance_pct
        starts_at = combine_central(day, clock).astimezone(timezone.utc)
        if rain is None or not _has_unambiguous_hour(starts_at):
            continue
        two_hour_rain = None
        if preference == "next_two_hours":
            two_hour_rain = _next_two_hours(snapshot["hourly"], starts_at, rain)
            if two_hour_rain is None:
                continue
            rain = two_hour_rain
        cautions = classify.concerns(
            classify.rain_level(rain),
            classify.wind_level(facts.appt_wind_mph),
            classify.temperature_level(facts.appt_temp_f, facts.appt_temp_f),
        )
        if service.weather_sensitivity == "interior":
            cautions = tuple(caution for caution in cautions if caution == "rain")
        candidates.append(Candidate(starts_at, window, facts, rain, two_hour_rain, cautions))

    interior_default = service.weather_sensitivity == "interior" and not preference
    candidates.sort(key=lambda item: _rank(item, preference, interior_default))
    return _choose(candidates)


def _rain_scope(preference):
    if preference == "next_two_hours":
        return "the highest hourly rain chance in the two hours after start"
    return "the start-hour rain chance"


def _reason(candidate, other, preference):
    interior = candidate.facts.weather_sensitivity == "interior"
    if interior and not preference:
        if other is None or candidate.starts_at < other.starts_at:
            return "This is the earliest eligible start and rain has less impact on interior work."
        return "This start is within your range and rain has less impact on interior work."

    scope = _rain_scope(preference)
    context = "for your arrival" if interior else "for exterior work"
    if other and candidate.rain_band == other.rain_band:
        text = f"The options have similar rain risk {context}"
        if preference == "earlier":
            timing = "comes earlier" if candidate.starts_at < other.starts_at else "is the later option"
            text += f", and this start {timing}"
    else:
        text = f"For this start, {scope} is {candidate.rain}% {context}"

    notes = {"rain": "rain remains a concern", "wind": "wind is a concern",
             "freezing": "temperatures may be at or below freezing"}
    concerns = [notes[name] for name in candidate.cautions]
    if concerns:
        text += ", and " + ", and ".join(concerns)
    return text + "."


def serialize_candidates(candidates, preference):
    return [{
        "window": {**candidate.window, "date": candidate.window["date"].isoformat()},
        "facts": candidate.facts.as_public_dict(),
        "starts_at": candidate.starts_at.isoformat(),
        "two_hour_rain_chance_pct": candidate.two_hour_rain,
        "reason": _reason(candidate, candidates[1 - index] if len(candidates) == 2 else None, preference),
    } for index, candidate in enumerate(candidates)]


def explain_comparison(cards, preference):
    first, second = cards
    rain_field = "two_hour_rain_chance_pct"
    first_rain, second_rain = (card[rain_field] if card[rain_field] is not None
                              else card["facts"]["appt_rain_chance_pct"] for card in cards)
    scope = _rain_scope(preference)
    if first_rain == second_rain:
        rain_comparison = f"The two starts have the same value for {scope}."
    else:
        direction = "lower" if first_rain < second_rain else "higher"
        rain_comparison = f"The first option has a {direction} value for {scope}."
    first_time, second_time = ((card["facts"]["date"], card["facts"]["time"]) for card in cards)
    timing = "an earlier" if first_time < second_time else "a later"
    comparisons = [rain_comparison, f"The first option offers {timing} start in your selected ranges."]
    try:
        reply = llm.request_comparison({
            "preference": preference or "best_for_service",
            "suggestions": cards,
        }, comparisons)
    except llm.LLMUnavailable:
        return None
    if set(reply) == {"comparison"} and reply["comparison"] in comparisons:
        return reply["comparison"]
    return None
