"""Model clients for weather explanations and appointment comparisons.

``request_explanation(facts)`` sends the system prompt and the prepared facts to
Ollama's ``/api/chat`` or Gemini's ``generateContent`` with an output schema.
The service layer validates the returned JSON object and builds fallback text.

The model receives prepared forecast and service facts. For a comparison it
also receives the candidate times and the allowed sentences. The inputs contain
no customer account details.

Every failure raises ``LLMUnavailable`` with a ``kind``:

* ``unreachable``: no connection or no configured Gemini API key;
* ``timeout``: no answer within ``LLM_TIMEOUT`` seconds;
* ``http``: the model endpoint answered with an error status;
* ``malformed``: the reply, or the model's content, is not a usable JSON object.

The exception never carries server text, URLs or model output.
"""

import json
from http.client import HTTPException
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from django.conf import settings

from guidance.schema import OUTPUT_SCHEMA

# Part of the accepted-output cache key (Task 6): change it whenever the prompt changes.
PROMPT_VERSION = "v1"
MAX_RESPONSE_BYTES = 64 * 1024
OPTIONS = {"temperature": 0, "num_predict": 220}
KEEP_ALIVE = "30m"

SYSTEM_PROMPT = "\n".join((
    "You explain a weather forecast to a customer of a car-detailing shop.",
    "Return one JSON object with the fields rain_level, wind_level, temperature_level, "
    "confidence, outlook, summary, service_explanation and uncertainty_note.",
    "Rules:",
    "- The facts in the user message are the only source of weather information.",
    "- Copy rain_level, wind_level, temperature_level, confidence and outlook exactly "
    "as they appear in the facts.",
    "- Never write a number that is not in the facts.",
    "- Write at most 2 short sentences per text field, in plain customer language.",
    "- summary explains the weather conditions in the facts.",
    "- service_explanation must explain only the provided service_consideration, "
    "with no products, techniques or instructions.",
    "- Make no promises, and never suggest changing, moving or cancelling the booking.",
    "- When lead_days is 3 or more, uncertainty_note must say the forecast may change. "
    "Otherwise it may be empty.",
    "- peak_hourly_rain_probability_pct is the highest chance of rain for any single hour "
    "of the date, never the chance of rain all day. "
    'Call it "the highest hourly rain probability".',
    "- Use appointment_hour_rain_probability_pct only for the appointment hour, and only "
    "when it is present.",
))


class LLMUnavailable(Exception):
    """The model gave no usable reply. ``kind`` says why."""

    KINDS = ("unreachable", "timeout", "http", "malformed")

    def __init__(self, kind: str):
        if kind not in self.KINDS:
            raise ValueError(f"Unknown LLMUnavailable kind: {kind!r}")
        super().__init__(f"AI model unavailable ({kind}).")
        self.kind = kind


def build_messages(facts) -> list[dict]:
    """The fixed system prompt, then the prepared facts as JSON."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": json.dumps(facts.as_prompt_dict())},
    ]


def request_explanation(facts) -> dict:
    """Return the model's JSON object, unvalidated, or raise ``LLMUnavailable``."""
    return _request(build_messages(facts), OUTPUT_SCHEMA)


def request_comparison(facts: dict, comparisons: list[str]) -> dict:
    """Ask the model to select an evidence-backed sentence for the result set."""
    messages = [
        {"role": "system", "content": "Choose the one supplied comparison that best explains "
         "the trade-off for this service and preference. Copy the sentence exactly."},
        {"role": "user", "content": json.dumps({"facts": facts, "comparisons": comparisons})},
    ]
    schema = {
        "type": "object",
        "properties": {"comparison": {"type": "string", "enum": comparisons}},
        "required": ["comparison"],
        "additionalProperties": False,
    }
    return _request(messages, schema)


def _request(messages: list[dict], schema: dict) -> dict:
    config = settings.GUIDANCE
    provider = config["LLM_PROVIDER"]
    # The handlers are ordered: HTTPError is a URLError, and URLError and
    # TimeoutError are OSErrors. "from None" drops the original exception, whose
    # text can contain hosts or server output.
    try:
        if provider == "gemini":
            request = _gemini_request(messages, schema, config)
        else:
            body = {
                "model": config["OLLAMA_MODEL"],
                "messages": messages,
                "stream": False,
                "format": schema,
                "options": OPTIONS,
                "keep_alive": KEEP_ALIVE,
            }
            request = Request(
                f"{config['OLLAMA_BASE_URL'].rstrip('/')}/api/chat",
                data=json.dumps(body).encode("utf-8"),
                headers={"Content-Type": "application/json"},
                method="POST",
            )
        with urlopen(request, timeout=config["LLM_TIMEOUT"]) as response:
            raw = response.read(MAX_RESPONSE_BYTES + 1)
    except HTTPError:
        raise LLMUnavailable("http") from None
    except URLError as exc:
        kind = "timeout" if isinstance(exc.reason, TimeoutError) else "unreachable"
        raise LLMUnavailable(kind) from None
    except TimeoutError:
        raise LLMUnavailable("timeout") from None
    except (OSError, ValueError):
        raise LLMUnavailable("unreachable") from None
    except HTTPException:
        raise LLMUnavailable("malformed") from None
    return _model_object(raw, provider)


def _gemini_request(messages: list[dict], schema: dict, config: dict) -> Request:
    if not config["GEMINI_API_KEY"]:
        raise LLMUnavailable("unreachable")

    system, user = messages
    # Gemini's structured output does not enforce maxLength. The app validator does.
    response_schema = {
        **schema,
        "properties": {
            field: {key: value for key, value in rules.items() if key != "maxLength"}
            for field, rules in schema["properties"].items()
        },
    }
    body = {
        "systemInstruction": {"parts": [{"text": system["content"]}]},
        "contents": [{"role": "user", "parts": [{"text": user["content"]}]}],
        "generationConfig": {
            "temperature": OPTIONS["temperature"],
            "maxOutputTokens": 1024,
            "responseMimeType": "application/json",
            "responseJsonSchema": response_schema,
        },
    }
    model = quote(config["GEMINI_MODEL"], safe="")
    request = Request(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        data=json.dumps(body).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    request.add_unredirected_header("X-goog-api-key", config["GEMINI_API_KEY"])
    return request


def _model_object(raw: bytes, provider: str) -> dict:
    """Decode a structured JSON object from the selected provider's reply."""
    if len(raw) > MAX_RESPONSE_BYTES:
        raise LLMUnavailable("malformed")
    try:
        reply = json.loads(raw)
        if provider == "gemini":
            candidate = reply["candidates"][0]
            if candidate["finishReason"] != "STOP":
                raise LLMUnavailable("malformed")
            content = "".join(
                part["text"] for part in candidate["content"]["parts"]
                if "text" in part and not part.get("thought")
            )
        else:
            content = reply["message"]["content"]
        output = json.loads(content)
    except (ValueError, KeyError, IndexError, TypeError, AttributeError, RecursionError):
        raise LLMUnavailable("malformed") from None
    if not isinstance(output, dict):
        raise LLMUnavailable("malformed")
    return output
