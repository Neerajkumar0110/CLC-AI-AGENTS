"""The two AI providers the chatbot can run on: Claude (Anthropic) and Gemini (Google).

`make_backend` picks Claude when ANTHROPIC_API_KEY is set, and Gemini otherwise
(see Settings.provider). Both backends take the same inputs, plain-text history
plus the tool functions, so the rest of the bot doesn't care which one runs.
"""

import inspect
import json
import logging
import threading
import time

import anthropic
from google import genai
from google.genai import errors, types

from chatbot.config import Settings, real_key

logger = logging.getLogger(__name__)

MODEL_COOLDOWN_SECONDS = 120  # skip a model that just failed, so later messages stay fast
MAX_TOOL_ROUNDS = 10
REVISE_MAX_TOKENS = 4000

# Gemini
GEMINI_RETRYABLE_STATUS = {408, 429, 500, 502, 503, 504}
GEMINI_TIMEOUT_MS = 45_000
RETRY_DELAYS = (2.0,)  # per Gemini model, before moving to the next fallback model

# Claude
CLAUDE_TIMEOUT_SECONDS = 60.0
CLAUDE_MAX_RETRIES = 2  # the Anthropic SDK retries rate limits, overloads and timeouts itself
# If Claude's safety checks decline a request, the API re-runs it on a fallback
# model inside the same call. Only these models accept the "default" form.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
FALLBACK_MODELS = {"claude-fable-5-2", "claude-fable-5-1", "claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5"}

NO_KEY_MESSAGE = (
    "No AI key is set. Add ANTHROPIC_API_KEY (Claude) or GEMINI_API_KEY (Gemini) "
    "to the project's .env file and restart."
)
REFUSAL_REPLY = (
    "Sorry, I can't help with that one. 🙏 I'm happy to answer questions about "
    "{site_name}'s services, or to book you a call with the team."
)


class AgentConfigurationError(Exception):
    """The agent cannot run because configuration (the API key) is missing or wrong."""


class AgentError(Exception):
    """The model call failed."""


class _ModelRotation:
    """Configured model order, but models that failed recently go to the back."""

    def __init__(self, models: list[str]) -> None:
        self.models = list(dict.fromkeys(models))
        self._cooldown: dict[str, float] = {}
        self._lock = threading.Lock()

    def order(self) -> list[str]:
        now = time.monotonic()
        with self._lock:
            healthy = [m for m in self.models if self._cooldown.get(m, 0) <= now]
            cooling = [m for m in self.models if self._cooldown.get(m, 0) > now]
        return healthy + cooling

    def failed(self, model: str) -> None:
        with self._lock:
            self._cooldown[model] = time.monotonic() + MODEL_COOLDOWN_SECONDS

    def ok(self, model: str) -> None:
        with self._lock:
            self._cooldown.pop(model, None)


def _schema(properties: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": properties, "required": required or []}


_STR = {"type": "string"}

TOOL_SCHEMAS = [
    {
        "name": "search_website",
        "description": "Search the company website for passages relevant to the query. Use this first "
                       "for any question about the company, its services, features, process, pricing "
                       "or contact details.",
        "input_schema": _schema({"query": {"type": "string", "description":
                                 'A short keyword-style query, for example "lead scoring categories".'}},
                                ["query"]),
    },
    {
        "name": "read_webpage",
        "description": "Read the full text of a web page: a page of the company website, or a public "
                       "link the visitor shared.",
        "input_schema": _schema({"url": {"type": "string", "description": "The full http(s) URL of the page."}},
                                ["url"]),
    },
    {
        "name": "list_website_pages",
        "description": "List every page of the company website that is indexed, with its title and URL.",
        "input_schema": _schema({}),
    },
    {
        "name": "save_lead",
        "description": "Save or update this visitor as a sales lead for the team. Only call after the "
                       "visitor clearly agreed to be contacted, and only with details the visitor typed "
                       "in this chat. Call again to add details later.",
        "input_schema": _schema({
            "consent": {"type": "boolean", "description": "True only if the visitor explicitly agreed to be contacted."},
            "name": {**_STR, "description": "The visitor's name."},
            "email": {**_STR, "description": "The visitor's email address, as they typed it."},
            "phone": {**_STR, "description": "The visitor's phone number, as they typed it."},
            "company": {**_STR, "description": "The visitor's company or organisation."},
            "requirement": {**_STR, "description": "What the visitor needs, in a sentence."},
            "budget": {**_STR, "description": "Their budget or budget range, as they said it."},
            "timeline": {**_STR, "description": "When they want to start or finish."},
            "purchase_intent": {**_STR, "description": 'How ready they are to buy, e.g. "comparing vendors", "ready to start".'},
            "notes": {**_STR, "description": "Anything else useful for the sales team."},
        }, ["consent"]),
    },
    {
        "name": "get_call_slots",
        "description": "List the next available times for a call with the team.",
        "input_schema": _schema({}),
    },
    {
        "name": "book_call",
        "description": "Book a call with the team in one of the slots from get_call_slots. Use it for "
                       "discovery calls and whenever the visitor wants to talk to a person.",
        "input_schema": _schema({
            "slot_id": {**_STR, "description": "The exact slot_id the visitor picked from get_call_slots."},
            "name": {**_STR, "description": "The visitor's name."},
            "consent": {"type": "boolean", "description": "True only if the visitor agreed to be contacted about the call."},
            "email": {**_STR, "description": "The visitor's email address, as they typed it."},
            "phone": {**_STR, "description": "The visitor's phone or WhatsApp number, as they typed it."},
            "topic": {**_STR, "description": 'A short title for the call, e.g. "Career coaching pricing".'},
            "summary": {**_STR, "description": "One or two sentences on what the visitor needs and why they want a person."},
            "preferred_channel": {**_STR, "description": "How they want to be reached: phone, whatsapp, email or video."},
        }, ["slot_id", "name", "consent"]),
    },
]


def run_tool(functions: dict, name: str, arguments: dict) -> tuple[dict, bool]:
    """Run one tool call. Returns (result, is_error). Unknown tools and bad
    arguments come back to the model as errors instead of raising."""
    fn = functions.get(name)
    if fn is None:
        return {"error": f"Unknown tool {name!r}."}, True
    if not isinstance(arguments, dict):
        return {"error": "Tool input must be a JSON object."}, True
    allowed = inspect.signature(fn).parameters
    try:
        return fn(**{k: v for k, v in arguments.items() if k in allowed}), False
    except TypeError as exc:  # a required argument is missing
        return {"error": f"Bad arguments for {name}: {exc}"}, True
    except Exception:
        logger.exception("Tool %s failed", name)
        return {"error": f"{name} failed unexpectedly."}, True


class GeminiBackend:
    """Gemini with automatic function calling: the SDK runs the tools itself."""

    name = "gemini"

    def __init__(self, settings: Settings, client=None) -> None:
        self.settings = settings
        self._client = client
        self.models = _ModelRotation([settings.model, *settings.fallback_models])

    def _get_client(self):
        if self._client is None:
            if not real_key(self.settings.gemini_api_key):
                raise AgentConfigurationError(NO_KEY_MESSAGE)
            self._client = genai.Client(
                api_key=self.settings.gemini_api_key,
                http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS),
            )
        return self._client

    def answer(self, system: str, history: list[dict], message: str, functions: dict) -> tuple[str, str]:
        contents = [
            types.Content(role="model" if m["role"] == "assistant" else "user", parts=[types.Part(text=m["content"])])
            for m in history
        ]
        contents.append(types.Content(role="user", parts=[types.Part(text=message)]))
        config = types.GenerateContentConfig(
            system_instruction=system,
            tools=list(functions.values()),
            temperature=0.3,
            automatic_function_calling=types.AutomaticFunctionCallingConfig(maximum_remote_calls=MAX_TOOL_ROUNDS),
        )
        return self._generate(contents, config)

    def complete(self, prompt: str) -> str:
        text, _model = self._generate(
            [types.Content(role="user", parts=[types.Part(text=prompt)])],
            types.GenerateContentConfig(temperature=0.1),
        )
        return text

    def _generate(self, contents, config) -> tuple[str, str]:
        """Call Gemini, retrying overload/rate-limit errors, then trying fallback models."""
        client = self._get_client()
        last_error: Exception | None = None
        for model in self.models.order():
            for attempt in range(len(RETRY_DELAYS) + 1):
                try:
                    response = client.models.generate_content(model=model, contents=contents, config=config)
                    self.models.ok(model)
                    return (response.text or "").strip(), model
                except errors.APIError as exc:
                    last_error = exc
                    if exc.code not in GEMINI_RETRYABLE_STATUS and exc.code != 404:
                        logger.exception("Gemini request failed")
                        raise AgentError(f"The AI model request failed ({exc.code}).") from exc
                    logger.warning("Gemini %s on %s (attempt %d): %s", exc.code, model, attempt + 1, exc.message)
                    # Unknown model, quota used up, deadline exceeded or retries used up: next model.
                    if exc.code in (404, 429, 504) or attempt == len(RETRY_DELAYS):
                        self.models.failed(model)
                        break
                    time.sleep(RETRY_DELAYS[attempt])
                except Exception as exc:
                    if "timeout" in type(exc).__name__.lower():  # httpx/httpx2/builtin timeouts
                        last_error = exc
                        logger.warning("Gemini timed out on %s (attempt %d)", model, attempt + 1)
                        self.models.failed(model)
                        break
                    logger.exception("Gemini request failed")
                    raise AgentError(f"The AI model request failed: {exc.__class__.__name__}") from exc
        raise AgentError(
            "The AI model is busy right now (high demand). Please try again in a moment."
        ) from last_error


class ClaudeBackend:
    """Claude through the Messages API, with our own tool-use loop."""

    name = "claude"

    def __init__(self, settings: Settings, client=None) -> None:
        self.settings = settings
        self._client = client
        self.models = _ModelRotation([settings.model, *settings.fallback_models])

    def _get_client(self):
        if self._client is None:
            if not real_key(self.settings.anthropic_api_key):
                raise AgentConfigurationError(NO_KEY_MESSAGE)
            self._client = anthropic.Anthropic(
                api_key=self.settings.anthropic_api_key,
                timeout=CLAUDE_TIMEOUT_SECONDS,
                max_retries=CLAUDE_MAX_RETRIES,
            )
        return self._client

    def _create(self, *, max_tokens: int | None = None, effort: str | None = None, **params):
        """One Messages API call. The SDK already retries overloads, rate limits and
        timeouts; after that the next configured model is tried."""
        client = self._get_client()
        last_error: Exception | None = None
        for model in self.models.order():
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"} if model in FALLBACK_MODELS else {}
            try:
                response = client.beta.messages.create(
                    model=model,
                    max_tokens=max_tokens or self.settings.max_tokens,
                    output_config={"effort": effort or self.settings.effort},
                    **extra,
                    **params,
                )
                self.models.ok(model)
                return response
            except (anthropic.AuthenticationError, anthropic.PermissionDeniedError) as exc:
                logger.error("Claude rejected the API key: %s", exc)
                raise AgentConfigurationError(
                    "The Claude API key was rejected. Check ANTHROPIC_API_KEY in .env and restart."
                ) from exc
            except (anthropic.RateLimitError, anthropic.InternalServerError,
                    anthropic.NotFoundError, anthropic.APIConnectionError) as exc:
                # Busy, overloaded, unknown model or network/timeout after the SDK's retries.
                last_error = exc
                logger.warning("Claude call failed on %s: %s", model, exc)
                self.models.failed(model)
            except anthropic.APIStatusError as exc:
                logger.exception("Claude request failed")
                raise AgentError(f"The AI model request failed ({exc.status_code}).") from exc
        raise AgentError(
            "The AI model is busy right now (high demand). Please try again in a moment."
        ) from last_error

    @staticmethod
    def _text(response) -> str:
        return "".join(getattr(b, "text", "") or "" for b in response.content if b.type == "text").strip()

    def answer(self, system: str, history: list[dict], message: str, functions: dict) -> tuple[str, str]:
        """The tool-use loop: call Claude, run the tools it asks for, send the
        results back, until it writes a final answer. Earlier turns are plain text,
        so no thinking blocks are replayed across turns."""
        messages = [*({"role": m["role"], "content": m["content"]} for m in history),
                    {"role": "user", "content": message}]
        system_blocks = [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}]
        for _round in range(MAX_TOOL_ROUNDS):
            response = self._create(system=system_blocks, tools=TOOL_SCHEMAS, messages=messages)
            model = getattr(response, "model", "") or ""
            if response.stop_reason == "refusal":
                return REFUSAL_REPLY.format(site_name=self.settings.site_name), model
            if response.stop_reason == "pause_turn":
                messages.append({"role": "assistant", "content": response.content})
                continue
            calls = [b for b in response.content if b.type == "tool_use"]
            if response.stop_reason != "tool_use" or not calls:
                return self._text(response), model
            # Send the assistant turn back unchanged (thinking blocks included), then
            # every tool result in ONE user message.
            messages.append({"role": "assistant", "content": response.content})
            results = []
            for call in calls:
                output, is_error = run_tool(functions, call.name, call.input)
                block = {"type": "tool_result", "tool_use_id": call.id,
                         "content": json.dumps(output, ensure_ascii=False, default=str)}
                if is_error:
                    block["is_error"] = True
                results.append(block)
            messages.append({"role": "user", "content": results})
        raise AgentError("The assistant took too many steps to answer. Please try rephrasing.")

    def complete(self, prompt: str) -> str:
        response = self._create(max_tokens=REVISE_MAX_TOKENS, effort="low",
                                messages=[{"role": "user", "content": prompt}])
        return "" if response.stop_reason == "refusal" else self._text(response)


def make_backend(settings: Settings, client=None):
    """Claude when ANTHROPIC_API_KEY is set, otherwise Gemini."""
    return ClaudeBackend(settings, client) if settings.provider == "claude" else GeminiBackend(settings, client)
