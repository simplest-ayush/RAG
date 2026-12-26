"""The only module that talks to the OpenAI API."""

import logging
import threading
import time
from dataclasses import dataclass

import openai

from app.core.config import Settings
from app.core.errors import LLMError, LLMNotConfiguredError
from app.models.domain import TokenUsage

logger = logging.getLogger(__name__)

STATUS_CACHE_SECONDS = 60


@dataclass(frozen=True)
class Completion:
    text: str
    usage: TokenUsage
    truncated: bool


class OpenAIService:
    def __init__(self, settings: Settings, http_client=None):
        self._settings = settings
        self.model = settings.openai_model
        self._client = None
        if settings.openai_configured:
            # The SDK retries connection errors, 408, 409, 429 and 5xx with exponential
            # backoff, and respects Retry-After.
            self._client = openai.OpenAI(
                api_key=settings.openai_api_key.get_secret_value().strip(),
                timeout=settings.openai_timeout_seconds,
                max_retries=settings.openai_max_retries,
                http_client=http_client,
            )
        self._status: tuple[float, dict] | None = None
        self._status_lock = threading.Lock()

    @property
    def configured(self) -> bool:
        return self._client is not None

    def require_configured(self) -> None:
        if not self.configured:
            raise LLMNotConfiguredError()

    def complete(
        self,
        messages: list[dict],
        *,
        max_tokens: int | None = None,
        response_format: dict | None = None,
    ) -> Completion:
        self.require_configured()
        options: dict = {}
        if self._settings.openai_temperature is not None:
            options["temperature"] = self._settings.openai_temperature
        if response_format:
            options["response_format"] = response_format
        try:
            response = self._client.chat.completions.create(
                model=self.model,
                messages=messages,
                max_completion_tokens=max_tokens or self._settings.openai_max_output_tokens,
                **options,
            )
        except openai.OpenAIError as exc:
            raise _translate(exc) from exc

        choice = response.choices[0] if response.choices else None
        text = ((choice.message.content if choice else None) or "").strip()
        if not text:
            raise LLMError("OpenAI returned an empty response. Please try again.", code="llm_empty")
        usage = response.usage
        return Completion(
            text=text,
            usage=TokenUsage(usage.prompt_tokens, usage.completion_tokens) if usage else TokenUsage(),
            truncated=choice.finish_reason == "length",
        )

    def estimate_cost(self, usage: TokenUsage) -> float | None:
        """USD cost, or None when prices are not configured."""
        price_in = self._settings.openai_input_cost_per_1m
        price_out = self._settings.openai_output_cost_per_1m
        if price_in is None or price_out is None:
            return None
        cost = usage.prompt_tokens * price_in + usage.completion_tokens * price_out
        return round(cost / 1_000_000, 6)

    def status(self) -> dict:
        """Check the key and model with a free metadata request, cached for a minute."""
        if not self.configured:
            return {
                "state": "not_configured",
                "model": self.model,
                "detail": "OPENAI_API_KEY is not set in the .env file.",
            }
        with self._status_lock:
            if self._status and time.monotonic() - self._status[0] < STATUS_CACHE_SECONDS:
                return self._status[1]
            try:
                self._client.with_options(timeout=10, max_retries=0).models.retrieve(self.model)
                result = {"state": "connected", "model": self.model, "detail": None}
            except openai.OpenAIError as exc:
                detail = _translate(exc).message
                result = {"state": "error", "model": self.model, "detail": detail}
            self._status = (time.monotonic(), result)
            return result


def _translate(exc: openai.OpenAIError) -> LLMError:
    """Map SDK errors to safe messages. The original text is not returned to clients."""
    logger.warning(
        "openai_request_failed",
        extra={"error": type(exc).__name__, "status": getattr(exc, "status_code", None)},
    )
    if isinstance(exc, openai.APITimeoutError):
        return LLMError("OpenAI took too long to respond.", code="llm_timeout", status_code=504)
    if isinstance(exc, openai.APIConnectionError):
        return LLMError("Could not reach OpenAI.", code="llm_unreachable")
    if isinstance(exc, openai.AuthenticationError | openai.PermissionDeniedError):
        return LLMError("OpenAI rejected the API key. Check OPENAI_API_KEY.", code="llm_auth")
    if isinstance(exc, openai.NotFoundError):
        return LLMError("The configured OPENAI_MODEL is not available.", code="llm_model_not_found")
    if isinstance(exc, openai.RateLimitError):
        if exc.code == "insufficient_quota":
            return LLMError(
                "The OpenAI account has no remaining credit.", code="llm_quota", status_code=503
            )
        return LLMError(
            "OpenAI rate limit reached. Try again shortly.", code="llm_rate_limited", status_code=429
        )
    if isinstance(exc, openai.BadRequestError):
        return LLMError("OpenAI rejected the request settings.", code="llm_bad_request")
    return LLMError("OpenAI could not complete the request.")
