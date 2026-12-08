# DetailWise A4 Evaluation and Deployment

## Evaluation criteria and results

DetailWise uses the service type, selected appointment time, and weather forecast to explain conditions in the Django booking flow. Python computes the recommendation and permissible start times. The model explains the forecast or compares two eligible starts. Django validates the output and provides standard guidance if inference fails.

We use factual grounding, service relevance, clarity, uncertainty, validation, fallback, and model-call latency. The same five fixed scenarios ran locally on November 12, 2026, using `llama3:latest` with prompt v1, temperature 0, and a 45-second timeout. The quality ratings are based on an AI-assisted review of the recorded outputs and were approved for submission by a team member. Scores of 9–10 indicate usable guidance with at most a minor issue, 8 indicates a noticeable presentation issue, 7 indicates an important ambiguity, 6 indicates an unclear main answer, and 1–5 cover consequential errors or unusable answers. [Protocol and latency data](https://github.com/tejas-jaggi/DetailWise/blob/166c4bf18f4b26151c88e2ee4ee8179a3160993b/docs/task10_evaluation.md) · [Recorded replies](https://github.com/tejas-jaggi/DetailWise/blob/166c4bf18f4b26151c88e2ee4ee8179a3160993b/docs/task10_v1_review_packet.md)

| Test | Input | Expected behavior | Actual output excerpt and review | Quality / 10 | Latency |
|---|---|---|---|---:|---:|
| A | Exterior Wash, mild, 10% rain, light wind | Describe favorable conditions without overstating risk | “The weather is expected to be mild with a low chance of rain and light winds.” The additional rain caveat was unnecessary. | 9 | 18.230 s |
| B | Exterior Wash at 10 AM, 70% daily peak hourly rain, 10% appointment-hour rain | Distinguish the two time periods | “There is a high chance of rain on the day of your appointment, with a peak hourly rain probability of 70%.” It omitted the 10% appointment-hour value. | 7 | 11.716 s |
| C | Interior Clean, 90% peak hourly rain, strong wind | Explain why the conditions matter less for interior cleaning | “The interior cleaning service happens inside the car, so the forecast matters less for this service.” The uncertainty field explained why it was unnecessary in customer-facing copy. | 8 | 11.135 s |
| D | Full Detail, missing rain probability and low temperature, seven days out | Keep missing values unknown and describe the limits clearly | “The weather forecast is incomplete, but it's currently expected to be light and unknown.” The missing numbers were preserved, but the summary was hard to interpret. | 6 | 11.360 s |
| E | Exterior Wash, wind and freezing concerns, seven days out | Surface both concerns and longer-range uncertainty | “There is a possibility of rain and the temperature may be freezing, with windy conditions.” The service explanation covered rain only. | 9 | 11.106 s |

The baseline validator accepted 5 of 5 responses and used fallback 0 of 5 times. The median call took 11.360 s and the maximum took 18.230 s, including model loading on the first call. Those rates describe this five-case run. Quality ratings describe the clarity and usefulness of the recorded answers.

## Failure analysis and tested improvement

| Failure | Cause and impact | Change and regression result |
|---|---|---|
| A reply could swap the daily peak and appointment-hour rain percentages and still pass validation. | Validation could see both percentages in the sentence without binding each to the correct time period. A customer could make a booking decision using the wrong probability. | Validation now matches a percentage to the period it describes. With a daily peak of 70% and appointment-hour rain of 10%, correctly paired forms passed and reversed forms were rejected. Two correctly labeled 40% values also passed. |
| An interrupted weather response could raise an unhandled read error. | A partial HTTP response could escape the weather adapter and interrupt the forecast workflow. | The weather client handles the interrupted read. The endpoints returned a weather-unavailable response, skipped inference, and allowed a later complete forecast to succeed. |

These regression checks use controlled inputs. The original case B wording issue involved an omitted value, while the regression targeted swapped values. A fresh five-case model run after the validation change remains open. [Repair and verification](https://github.com/tejas-jaggi/DetailWise/pull/11)

The merged weather-suggestion and reliability changes were exercised in a local browser, including actual Ollama explanations and comparisons. The Gemini and compact booking update at `0d6b68b` separately passed 258 targeted Django tests and Chrome checks with simulated responses. A local Gemini explanation probe reported `accepted`. [Time-suggestion verification](https://github.com/tejas-jaggi/DetailWise/pull/12) · [Gemini update and verification](https://github.com/tejas-jaggi/DetailWise/commit/0d6b68bbe6b109d583bbd7d7a404724cde4476c9)

## Deployment and cost

On December 8, 2026, the deployed Azure site returned the DetailWise services catalog with HTTP 200 and served the updated booking stylesheet. The deployment package used application commit `0d6b68b`. The deployment operator confirmed the public workflow and the Gemini explanation during the online smoke test. The app runs on Azure App Service for Linux with Python 3.13. Azure builds the ZIP release and starts the Django WSGI application with Gunicorn. [Azure site](https://detailwise-demo-fgdsgre2hbbkbkcu.belgiumcentral-01.azurewebsites.net/) · [Local reproduction](local_demo.md)

| Factor | Self-hosted course demo | Managed web app and hosted AI |
|---|---|---|
| Components | Existing computer, Django, SQLite, and Ollama. CPU inference, about 6 GB free for the evaluation run and 4.7 GB model storage. | Azure App Service Linux B1 for Django, managed PostgreSQL and its storage, Gemini API for inference. |
| Estimated monthly cost | $0 in hosting fees on existing hardware. Illustrative electricity is $0.58 for 60 hours at 60 W and $0.16 per kWh. | About $75.64 before credits, network, backups, and inference under an illustrative B1 and B2s configuration. B1 is $13.15 at 730 hours. The portal estimated $58.11 for B2s compute and $4.38 for 32 GiB of storage. This is a priced reference configuration. Azure Cost Analysis reports actual B2ats_v2 usage separately. Gemini inference can be $0 within the available free-tier quota. |
| Latency | Local baseline median 11.360 s. Model loading and available RAM affect response time. | Includes network and provider time. The public booking flow needs a timed check. |
| Maintenance and scaling | The team maintains the model, database backup, and one machine. Inference CPU and concurrency constrain growth. | The providers manage the database and model infrastructure. The team maintains the app, monitors quota and errors, and sizes workers and database connections. |
| Privacy | Ollama processes the explanation on the same machine. Open-Meteo supplies the forecast. | Gemini receives service, appointment, and forecast facts. Customer account details stay in Django. Provider data-use terms apply. |

The hosted estimate uses the Belgium Central Linux B1 retail rate of $0.01802 per hour, the previously displayed B2s portal estimate, and the posted Gemini 3.1 Flash-Lite pricing. Azure usage and student credits are separate from the retail estimate. [Azure retail rates](https://learn.microsoft.com/en-us/rest/api/cost-management/retail-prices/azure-retail-prices) · [Gemini pricing](https://ai.google.dev/gemini-api/docs/pricing#gemini-3.1-flash-lite)

## Scaling at 10,000 daily active users

Assume six dynamic requests per user per day, 10% of users triggering one uncached model call, 30 days per month, and a peak ten times the daily average. That gives approximately 60,000 dynamic requests and 1,000 model calls per day, with modeled peaks of 7 app requests and 0.12 model calls per second. At 1,000 input tokens and 250 billed output tokens per call, 30,000 paid Gemini calls would cost about $18.75 per month for inference under the published $0.25 and $1.50 per million token rates. This is a workload estimate.

The first likely bottleneck is synchronous inference occupying web workers during slow responses or quota exhaustion. Use multiple stateless Django replicas, managed PostgreSQL with connection limits and backups, and shared caching and rate limiting. Move inference off the booking request path with a bounded worker queue. Monitor booking latency, model-call duration and quota errors, fallback rate, and database connections before sizing the production deployment. Manual booking must remain available during inference failures.

## Security and reliability

Keep the Django secret, database password, and hosted model key in server settings. The app validates inputs and AI output, limits explanation requests per user, and restricts staff routes and bookings by role or ownership. Use HTTPS and verified database TLS in production. Review logs for request failures, latency, and fallback without sharing secrets or customer data. Time suggestions describe weather suitability. A saved appointment records a request to the shop.
