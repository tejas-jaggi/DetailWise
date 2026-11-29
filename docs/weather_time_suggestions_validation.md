# Weather-based time suggestions validation

The November 20, 2026 browser walkthrough used Chrome, a disposable SQLite database, a fixed Central Time clock and a fixed forecast. The Ollama comparison was simulated as a timeout.

| Check | Observed result |
| --- | --- |
| Saturday morning with blank booking date and time | Three actions after service selection. Choose Saturday morning, select **Suggest a Time**, then select **Use This Time**. The same three actions replaced a booking date initially set to Sunday. |
| Range and forecast accuracy | Both starts fell in the selected Saturday range of 9:00–11:45 AM. The 9:15 AM card showed 15% for 9–10 AM and the 10:15 AM card showed 45% for 10–11 AM. Each reason used its card's forecast value and named exterior work. The morning card and the applied forecast agreed on 15%, and the forecast separately showed the daily peak of 85%. |
| Apply and save | Applying filled both fields, showed the reason and reused the comparison snapshot without another forecast request. The booking count stayed at zero. **Save booking** created one record. No automatic **Explain this forecast** request was sent. |
| Custom range and two-hour preference | Added a Sunday custom range as the second window. Its result stayed within the chosen bounds and displayed the highest hourly rain chance over the two hours after start. The fixed forecast tests checked all three overlapping intervals for a 9:15 AM start and exclusion when one was missing. |
| Changing inputs and expiration | Editing the applied time cleared the reason and requested a new forecast. Delayed comparison responses were discarded after preference and availability changes. An expired card could not fill the booking fields. |
| Weather and AI fallback | The simulated model timeout left the standard suggestions usable. A simulated unavailable suggestion response still allowed a separate manual booking to save. Targeted Django tests also covered rejected model output, quota denial and missing forecast data. |

The automated checks used seeded services and fixed forecasts to cover exterior, mixed and interior ranking, the earlier-start preference, overlapping windows, access control and saved 9:17 AM appointments. Suggestion candidates are excluded when a daylight-saving transition leaves an overlapping forecast interval ambiguous in the provider's local timestamps. The optional comparison uses Ollama to choose one evidence-backed sentence and validates it against the sentences supplied by Python. The walkthrough used no live Open-Meteo or Ollama calls.

The focused Django run passed all 183 tests across booking time validation, booking management, suggestions, forecast facts, fallback text, Ollama transport, panel and guidance endpoints. The panel tests also ran the 33 JavaScript state checks. The configured local SQLite preview passed the Django system check and HTTP checks for the catalog, the signed-out booking redirect and the suggestion script.

## November 29, 2026 integration check

A temporary copy combined the feature changes based on `fc85a9e` with the weather and validation fixes from `f89ca0c`. All 49 targeted Django tests passed. With **Earlier start**, interior cleaning ranked Friday at 70% start-hour rain ahead of Saturday at 15%. When Friday's rain value was missing, the default and earlier preferences kept Friday using its other hourly weather. Rain-specific preferences excluded it. All 34 JavaScript state tests passed, including display of a known 0% appointment-hour value in a response without interval bounds.

Two Chrome checks used a disposable database and simulated external responses. With a fixed forecast and a model timeout, applying 9:15 AM showed 10% for 9–10 AM in both the card and panel. Applying made no additional forecast or explanation request. The booking count went from zero to one only after **Save booking**. With an interrupted weather response, the page offered no candidates and the customer successfully saved a manually selected 10:15 AM start.
