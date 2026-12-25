"""The only place that talks to an external AI service.

Another service can replace ChatCompletionsProvider by offering the same name, model and
complete_json. Nothing here can reach the database or the stored files.
"""

import logging
import math
import random
import re
import time
from collections.abc import Callable
from typing import Protocol

import httpx

from app.core.config import Settings

logger = logging.getLogger("invoiceproof.ai")

TIMEOUT_SECONDS = 60
MAX_ATTEMPTS = 3
# No new attempt starts later than this after the first one. With the last answer's own timeout,
# that stays well below the 5 minutes after which an extraction counts as interrupted.
RETRY_WINDOW_SECONDS = 120
# First wait for each status when the service does not say how long to wait. It doubles each time.
# 498 is Groq's "over capacity". Other refusals, such as a wrong key, would only be repeated.
RETRY_WAITS = {429: 10, 498: 5, 500: 2, 502: 2, 503: 5, 504: 2}
NO_ANSWER_WAIT = 2
# Without a limit of our own, Groq cut answers off after 3,072 tokens, hidden reasoning included.
# The limit grows with the document, because every row is copied into the answer. It is not simply
# set to the maximum, because services count it against the account's tokens per minute.
MIN_OUTPUT_TOKENS = 3_072
MAX_OUTPUT_TOKENS = 65_536  # what openai/gpt-oss-120b supports
REASONING_TOKENS = 2_048
ANSWER_TOKENS_PER_CHARACTER = 0.4  # measured: 0.25 for compact JSON, 0.4 for indented JSON
MIN_ANSWER_TOKENS_PER_CHARACTER = 0.25
# Groq's error code when the tokens ran out, or the model failed, before the JSON was finished.
JSON_NOT_FINISHED = "json_validate_failed"
OUTPUT_LIMIT_NAMES = {"groq": "max_completion_tokens", "openrouter": "max_tokens"}
URLS = {
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "openrouter": "https://openrouter.ai/api/v1/chat/completions",
}
# OpenRouter forwards to other companies. Use only those that do not keep the text, and that
# support JSON mode.
EXTRA_BODY = {
    "groq": {},
    "openrouter": {"provider": {"data_collection": "deny", "require_parameters": True}},
}


class AIUnavailableError(Exception):
    """The service gave no answer. The message is safe to show to the user."""


class AIIncompleteAnswerError(Exception):
    """The answer was cut off. The part that arrived can look complete, but must not be used."""

    def __init__(self, partial: str | None = None) -> None:
        super().__init__("The AI's answer was cut off.")
        self.partial = partial


class AIProvider(Protocol):
    name: str
    model: str

    def complete_json(self, system: str, user: str) -> str:
        """Return the raw JSON text of a complete answer.

        Raises AIUnavailableError or AIIncompleteAnswerError.
        """


class ChatCompletionsProvider:
    """Groq and OpenRouter both accept the OpenAI chat completions format."""

    def __init__(
        self,
        name: str,
        model: str,
        api_key: str,
        transport: httpx.BaseTransport | None = None,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.name = name
        self.model = model
        self._api_key = api_key
        self._transport = transport
        self._sleep = sleep
        self._clock = clock

    def complete_json(self, system: str, user: str) -> str:
        body = {
            "model": self.model,
            "temperature": 0,
            "response_format": {"type": "json_object"},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            OUTPUT_LIMIT_NAMES[self.name]: _output_limit(user),
            **EXTRA_BODY[self.name],
        }
        return self._send(body, min_output=math.ceil(len(user) * MIN_ANSWER_TOKENS_PER_CHARACTER))

    def _send(self, body: dict, min_output: int) -> str:
        """Return the first complete answer. Temporary problems are tried again a few times."""
        started = self._clock()
        for attempt in range(MAX_ATTEMPTS):
            wait = None
            try:
                with httpx.Client(timeout=TIMEOUT_SECONDS, transport=self._transport) as client:
                    response = client.post(
                        URLS[self.name],
                        json=body,
                        headers={"Authorization": f"Bearer {self._api_key}"},
                    )
            except httpx.HTTPError as failure:
                logger.warning("ai_request_failed type=%s", type(failure).__name__)
                error = AIUnavailableError("The AI service did not respond. Try again.")
                if isinstance(failure, httpx.TransportError):
                    wait = _backoff(NO_ANSWER_WAIT, attempt)
            else:
                status = response.status_code
                try:
                    if status == 200:
                        return _read_answer(response)
                    if status == 400 and _error_details(response).get("code") == JSON_NOT_FINISHED:
                        raise AIIncompleteAnswerError
                except AIIncompleteAnswerError as incomplete:
                    logger.warning("ai_answer_incomplete status=%s", status)
                    error = incomplete
                    wait = 0 if self._leave_more_room(body) else None
                else:
                    # The body is not logged, because it can quote the document.
                    logger.warning("ai_request_refused status=%s", status)
                    asked_wait = _asked_wait(response)
                    error = AIUnavailableError(_refusal(status, asked_wait))
                    if status == 413 and self._fit_account_limit(body, response, min_output):
                        wait = 0
                if status in RETRY_WAITS:
                    wait = _backoff(RETRY_WAITS[status], attempt)
                    if asked_wait is not None:
                        # Never sooner than asked. A little later, so that retries spread out.
                        wait = asked_wait + random.uniform(0, 1)
            elapsed = self._clock() - started
            is_last = attempt == MAX_ATTEMPTS - 1
            if wait is None or is_last or elapsed + wait > RETRY_WINDOW_SECONDS:
                raise error from None
            logger.info("ai_request_retry attempt=%s wait_seconds=%.1f", attempt + 2, wait)
            self._sleep(wait)
        raise AssertionError("unreachable")

    @property
    def _can_reason_less(self) -> bool:
        return self.name == "groq" and self.model.startswith("openai/gpt-oss")

    def _leave_more_room(self, body: dict) -> bool:
        """Change a request whose answer was cut off. False if there is nothing left to change."""
        limit_name = OUTPUT_LIMIT_NAMES[self.name]
        if self._can_reason_less:
            # Reasoning shares the output limit, and took up to two thirds of it in cut-off answers.
            if body.get("reasoning_effort") == "low":
                return False
            body["reasoning_effort"] = "low"
            return True
        if body[limit_name] == MAX_OUTPUT_TOKENS:
            return False
        body[limit_name] = min(2 * body[limit_name], MAX_OUTPUT_TOKENS)
        return True

    def _fit_account_limit(self, body: dict, response: httpx.Response, min_output: int) -> bool:
        """Lower the output limit if the request is larger than the account's tokens per minute.

        Groq then answers "Limit 8000, Requested 8102". False if the rows would no longer fit.
        """
        numbers = re.search(
            r"Limit (\d{1,9}), Requested (\d{1,9})", str(_error_details(response).get("message"))
        )
        if not numbers:
            return False
        excess = int(numbers[2]) - int(numbers[1])
        limit_name = OUTPUT_LIMIT_NAMES[self.name]
        if excess <= 0 or body[limit_name] - excess < min_output:
            return False
        body[limit_name] -= excess
        if self._can_reason_less:
            body["reasoning_effort"] = "low"
        return True


def _output_limit(user: str) -> int:
    needed = REASONING_TOKENS + math.ceil(len(user) * ANSWER_TOKENS_PER_CHARACTER)
    return min(max(needed, MIN_OUTPUT_TOKENS), MAX_OUTPUT_TOKENS)


def _read_answer(response: httpx.Response) -> str:
    """Return the text only if the service says that it is complete."""
    try:
        choice = response.json()["choices"][0]
        text = choice["message"]["content"] or ""
        ending = choice.get("finish_reason")
    except (ValueError, LookupError, TypeError, AttributeError):
        ending = None
    if ending == "length":
        # JSON mode can still close the brackets, so a cut-off answer may be valid JSON.
        raise AIIncompleteAnswerError(text)
    if ending != "stop":
        raise AIUnavailableError("The AI service sent an unexpected answer. Try again.")
    return text


def _error_details(response: httpx.Response) -> dict:
    try:
        details = response.json()["error"]
    except (ValueError, LookupError, TypeError):
        return {}
    return details if isinstance(details, dict) else {}


def _backoff(first_wait: float, attempt: int) -> float:
    return first_wait * 2**attempt + random.uniform(0, 1)


def _asked_wait(response: httpx.Response) -> float | None:
    """Read the Retry-After header in seconds. Its rarely used date form is ignored."""
    try:
        seconds = float(response.headers.get("retry-after", ""))
    except ValueError:
        return None
    return seconds if 0 <= seconds < float("inf") else None


def _refusal(status_code: int, asked_wait: float | None = None) -> str:
    if status_code in (401, 403):
        return "The AI service refused the API key. Check AI_API_KEY in the backend's .env file."
    if status_code == 404:
        return "The AI service does not know this model. Check AI_MODEL in the backend's .env file."
    if status_code == 413:
        return "This document is too long for the AI service's limit on this account."
    if status_code == 429 and asked_wait and asked_wait > 60:
        minutes = math.ceil(asked_wait / 60)
        return f"The AI service's usage limit was reached. Try again in about {minutes} minutes."
    if status_code == 429:
        return "The AI service's usage limit was reached. Try again later."
    return "The AI service could not process this document. Try again."


def create_provider(settings: Settings) -> AIProvider | None:
    """Return None when no AI service is configured. The rest of the app works without it."""
    api_key = settings.ai_api_key.get_secret_value()
    if not api_key or not settings.ai_model:
        return None
    return ChatCompletionsProvider(settings.ai_provider, settings.ai_model, api_key)
