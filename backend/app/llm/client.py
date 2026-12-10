"""Block: call the language model, safely.

Spec
----
ModelClient(api_key, model, timeout_seconds, base_url=OPENROUTER_URL)
  complete(messages, response_schema) -> dict

Input:  chat `messages` ([{"role": "system"|"user", "content": "..."}]) and a
        JSON Schema the answer must match.
Output: the parsed JSON object the model returned.

Rules:
- OpenRouter speaks the OpenAI chat-completions API: POST
  {base_url}/chat/completions with "Authorization: Bearer <key>".
  The key is OPENROUTER_API_KEY and the model is FURSAH_MODEL in backend/.env
  (settings.openrouter_api_key, settings.model). Never log or print the key.
- Every call has a time limit (timeout_seconds) -> ModelTimeoutError.
- HTTP 401 -> ModelKeyRejectedError (retrying cannot help).
- HTTP 429 -> ModelRateLimitedError; 5xx or a network error -> retry at most
  twice with a short wait, then ModelExecutionError.
- Answer that is not JSON, or JSON that does not match response_schema
  -> InvalidModelOutputError.
- All errors are in infrastructure/errors.py; their messages are already
  written for users.

Check: checks/test_llm_client.py runs your client against a small local fake
server, so it needs no key and no network.
"""
from __future__ import annotations

import json
import logging
import re
import time
from typing import Any

import httpx
import jsonschema

from ..infrastructure.errors import (
    InvalidModelOutputError,
    ModelExecutionError,
    ModelKeyRejectedError,
    ModelRateLimitedError,
    ModelTimeoutError,
)
from ..infrastructure.observability import start_span

OPENROUTER_URL = "https://openrouter.ai/api/v1"

MAX_RETRIES = 2            # after the first call: 3 calls at most
RETRY_WAIT_SECONDS = 0.5   # short, and doubled once: 0.5 s, then 1 s
RAW_LOG_LIMIT = 500        # characters of a bad answer kept in the log
SPAN_TEXT_LIMIT = 8000     # characters of prompt/answer kept on a trace span

logger = logging.getLogger(__name__)

# Some models wrap JSON in a Markdown fence even when asked not to.
_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


class _Retryable(Exception):
    """A failure worth one more try (5xx or a network error). Internal only."""


class ModelClient:
    def __init__(self, api_key: str, model: str, timeout_seconds: float, base_url: str = OPENROUTER_URL) -> None:
        self.api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self.base_url = base_url.rstrip("/")

    def __repr__(self) -> str:
        # Never show the key, even in a traceback or a debugger.
        return f"ModelClient(model={self.model!r}, base_url={self.base_url!r})"

    def complete(self, messages: list[dict], response_schema: dict) -> dict:
        body = {
            "model": self.model,
            "messages": messages,
            "temperature": 0,
            # Ask for the schema; we still validate the answer ourselves below.
            "response_format": {
                "type": "json_schema",
                "json_schema": {"name": "answer", "strict": True, "schema": response_schema},
            },
        }
        # One LLM span per call: the prompt and the answer, never the key or headers.
        with start_span("llm.complete", **{"openinference.span.kind": "LLM", "llm.model_name": self.model,
                                           "input.value": json.dumps(messages, ensure_ascii=False)[:SPAN_TEXT_LIMIT],
                                           "input.mime_type": "application/json"}) as span:
            # One time limit for the whole call, retries included.
            deadline = time.monotonic() + self.timeout_seconds
            for attempt in range(MAX_RETRIES + 1):
                try:
                    reply = self._post(body, deadline)
                    break
                except _Retryable as exc:
                    wait = RETRY_WAIT_SECONDS * (2 ** attempt)
                    if attempt == MAX_RETRIES or time.monotonic() + wait >= deadline:
                        raise ModelExecutionError() from exc
                    logger.warning("Model call failed (%s); retry %d of %d", exc, attempt + 1, MAX_RETRIES)
                    time.sleep(wait)
            span.set_attribute("llm.retries", attempt)
            usage = reply.get("usage") if isinstance(reply, dict) else None
            if isinstance(usage, dict):
                for key, name in (("prompt_tokens", "prompt"), ("completion_tokens", "completion"),
                                  ("total_tokens", "total")):
                    if isinstance(usage.get(key), int):
                        span.set_attribute(f"llm.token_count.{name}", usage[key])
            answer = self._parse(reply, response_schema)
            span.set_attribute("output.value", json.dumps(answer, ensure_ascii=False)[:SPAN_TEXT_LIMIT])
            span.set_attribute("output.mime_type", "application/json")
            return answer

    def _post(self, body: dict, deadline: float) -> dict:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ModelTimeoutError()
        headers = {"Authorization": f"Bearer {self.api_key}", "Content-Type": "application/json"}
        try:
            response = httpx.post(f"{self.base_url}/chat/completions", json=body, headers=headers, timeout=remaining)
        except httpx.TimeoutException as exc:
            raise ModelTimeoutError() from exc
        except httpx.TransportError as exc:
            # Only the exception's class name: its text could carry request details.
            raise _Retryable(type(exc).__name__) from None

        status = response.status_code
        if status == 401:
            raise ModelKeyRejectedError()
        if status == 429:
            raise ModelRateLimitedError(retry_after=_retry_after(response))
        if status >= 500:
            raise _Retryable(f"HTTP {status}")
        if status >= 400:
            logger.error("Model request refused: HTTP %d %s", status, response.text[:RAW_LOG_LIMIT])
            raise ModelExecutionError()
        try:
            return response.json()
        except ValueError as exc:
            logger.error("Model reply is not JSON: %r", response.text[:RAW_LOG_LIMIT])
            raise InvalidModelOutputError() from exc

    def _parse(self, reply: Any, schema: dict) -> dict:
        try:
            content = reply["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            logger.error("Model reply has no message: %r", str(reply)[:RAW_LOG_LIMIT])
            raise InvalidModelOutputError() from exc
        if not isinstance(content, str):
            logger.error("Model message has no text content: %r", str(content)[:RAW_LOG_LIMIT])
            raise InvalidModelOutputError()

        fenced = _FENCE.match(content)
        text = fenced.group(1) if fenced else content
        try:
            answer = json.loads(text)
        except ValueError as exc:
            logger.error("Model answer is not JSON: %r", content[:RAW_LOG_LIMIT])
            raise InvalidModelOutputError() from exc
        if not isinstance(answer, dict):
            logger.error("Model answer is not a JSON object: %r", content[:RAW_LOG_LIMIT])
            raise InvalidModelOutputError()
        try:
            jsonschema.validate(answer, schema)
        except jsonschema.ValidationError as exc:
            logger.error("Model answer does not match the schema (%s): %r", exc.message, content[:RAW_LOG_LIMIT])
            raise InvalidModelOutputError() from exc
        return answer


def _retry_after(response: httpx.Response) -> float | None:
    try:
        return float(response.headers["Retry-After"])
    except (KeyError, ValueError):
        return None
