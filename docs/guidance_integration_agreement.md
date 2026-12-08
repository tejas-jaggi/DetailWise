# Weather guidance integration agreement

Prepared November 27, 2026 for parallel work on the DetailWise booking page. The acceptance cases below describe the intended behavior. Record actual results alongside the corresponding fix or feature commit.

## Branches and ownership

| Branch | Starting point | Owns |
| --- | --- | --- |
| `codex/guidance-reliability-fixes` (this checkout) | GitHub `main` at `df7e6bb` | Correct the binding of rain percentages to their meaning in model replies. Handle interrupted reads from Open-Meteo. Primary files are `guidance/validation.py`, `guidance/weather.py` and their regression tests. |
| `codex/weather-time-suggestions` (AI feature checkout) | Existing local feature at `fc85a9e`, based on the same `main` | Owns candidate ranking, optional model comparison, suggestion cards and applying a selected time. Owns changes to the suggestion endpoint and its UI tests. |

Both branches consume the facts built in `guidance/facts.py`. If either changes a shared field, endpoint response or fallback meaning, document the old and new example here and update the affected reader and test together. An internal implementation change that preserves the interface can proceed independently.

## Weather facts at the interface

All appointment dates and displayed clock hours use `America/Chicago`. Python supplies the values used by the UI and the model.

| Customer JSON field | Meaning | Explanation prompt field |
| --- | --- | --- |
| `facts.peak_rain_chance_pct` | Highest hourly rain probability on the selected local date | `peak_hourly_rain_probability_pct` |
| `facts.appt_rain_chance_pct` | Rain probability for the clock hour containing the appointment. A 09:15 start uses 09:00–10:00. | `appointment_hour_rain_probability_pct` |
| `facts.appt_rain_interval` (feature branch) | Optional pair of local hour bounds, e.g. `["09:00", "10:00"]`. The feature emits this when appointment-hour rain is available. | UI metadata |
| `suggestions[].two_hour_rain_chance_pct` (feature branch) | Maximum of the hourly probabilities overlapping the two hours after the proposed start, when that preference applies. | Comparison input on the suggestion card |

A numeric zero is a known value. Missing numeric facts are `null` in customer JSON and omitted from the explanation prompt. A reader of the existing forecast endpoint must also accept a response without `appt_rain_interval`. When both daily peak and appointment-hour values appear in prose, each value must describe its own time scope.

## Outcomes visible to the customer

- With a usable forecast, `POST /guidance/explain/` returns HTTP 200 with `status="available"`. An accepted model reply uses `source="ai"`. A rejected model reply uses `source="fallback"` and `fallback_reason="ai_rejected"`. An unavailable model uses `fallback_reason="ai_unavailable"`.
- If an Open-Meteo response body is cut short, the weather client raises `WeatherUnavailable`. For valid, admitted requests, `GET /guidance/forecast/` and `POST /guidance/explain/` return HTTP 200 with `status="weather_unavailable"`, `facts=null`, `sections=[]` and `source=null`. The explanation path skips inference, and a subsequent request can retry the forecast. Existing input, access and quota responses retain their current meanings.
- On the feature branch, Python ranks the starts and builds the cards. A model comparison is optional. When the forecast is usable but the model fails or quota is exhausted, the cards remain usable with `source="fallback"` and `comparison=null`. Applying a card fills the booking form. Only the customer's explicit save writes the booking.

## Acceptance and merge order

| Check | Observable result |
| --- | --- |
| Rain labels, both branches | With a daily peak of 70% and a 10% appointment hour, the correctly paired sentence passes. Swapping the two values in the same sentence triggers rejection and standard guidance. Correctly labeled equal values also pass. An absent appointment-hour value stays unknown. |
| Interrupted forecast, repair branch | Simulate `http.client.IncompleteRead` while reading the response body. Check the unavailable response above and a successful retry with a complete response. |
| Booking workflow, after integration | Select 09:15 and check the 09:00–10:00 rain label. With a simulated model timeout, apply a standard suggestion and verify the booking count changes only on save. With weather unavailable, save a manually selected time. |

Merge the repair branch into `main` first, then bring that `main` into the AI feature branch. On the combined code, run the targeted validator, weather, endpoint and suggestion tests and the booking workflow above. Record the commit and outcomes, identifying fixed forecasts and simulated model responses separately from live checks.
