"""Configurable LLM provider layer.

`get_chat_model(provider)` returns a LangChain chat model for:
* ``ollama``  — local execution through Ollama (default)
* ``openai``  — any OpenAI-compatible API (OpenAI, Groq, Mistral, OpenRouter…)

`invoke_structured()` asks the model for output matching a Pydantic schema and
falls back to tolerant JSON extraction, because small local models do not
always honour structured-output instructions perfectly.
"""

from __future__ import annotations

import json
import logging
import re
import time
from functools import lru_cache
from typing import TypeVar

import httpx
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, ValidationError

from app.core.config import get_settings
from app.core.exceptions import LLMError, ValidationFailedError

logger = logging.getLogger(__name__)

T = TypeVar("T", bound=BaseModel)

SUPPORTED_PROVIDERS = ("ollama", "openai")


def resolve_provider(provider: str | None) -> str:
    settings = get_settings()
    name = (provider or settings.llm_provider).lower().strip()
    if name not in SUPPORTED_PROVIDERS:
        raise ValidationFailedError(f"Unknown LLM provider '{name}'. Use one of {SUPPORTED_PROVIDERS}.")
    if name == "openai" and not settings.openai_enabled:
        raise ValidationFailedError("External provider selected but OPENAI_API_KEY is not configured in .env.")
    return name


def model_name_for(provider: str) -> str:
    settings = get_settings()
    return settings.ollama_model if provider == "ollama" else settings.openai_model


@lru_cache(maxsize=8)
def get_chat_model(provider: str) -> BaseChatModel:
    settings = get_settings()
    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=settings.ollama_model,
            base_url=settings.ollama_base_url,
            temperature=settings.llm_temperature,
            num_ctx=settings.ollama_num_ctx,
            client_kwargs={"timeout": settings.llm_timeout_seconds},
        )
    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=settings.openai_model,
            api_key=settings.openai_api_key,
            base_url=settings.openai_base_url,
            temperature=settings.llm_temperature,
            timeout=settings.llm_timeout_seconds,
            max_retries=2,
        )
    raise ValidationFailedError(f"Unknown provider {provider}")


_JSON_BLOCK = re.compile(r"\{.*\}", re.DOTALL)


def extract_json(text: str) -> dict:
    """Extract the first JSON object from model text (handles ``` fences and prose)."""
    cleaned = text.strip()
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.MULTILINE)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        match = _JSON_BLOCK.search(cleaned)
        if not match:
            raise
        return json.loads(match.group(0))


def invoke_structured(
    schema: type[T],
    system_prompt: str,
    user_prompt: str,
    provider: str,
    *,
    attempts: int = 2,
) -> T:
    """Call the LLM and return a validated instance of `schema`.

    Strategy: native structured output (JSON schema for Ollama, tool calling for
    OpenAI-compatible APIs); if parsing fails, extract JSON from the raw text and
    validate it. Raises `LLMError` after `attempts` failures.
    """
    llm = get_chat_model(provider)
    method = "json_schema" if provider == "ollama" else "function_calling"
    structured = llm.with_structured_output(schema, method=method, include_raw=True)
    messages = [SystemMessage(content=system_prompt), HumanMessage(content=user_prompt)]

    last_error: Exception | None = None
    for attempt in range(1, attempts + 1):
        started = time.perf_counter()
        try:
            result = structured.invoke(messages)
            parsed = result.get("parsed") if isinstance(result, dict) else result
            if isinstance(parsed, schema):
                return parsed
            raw = result.get("raw") if isinstance(result, dict) else None
            content = getattr(raw, "content", "") if raw is not None else ""
            if content:
                return schema.model_validate(extract_json(str(content)))
            last_error = LLMError(f"Empty structured output ({result.get('parsing_error') if isinstance(result, dict) else ''})")
        except (ValidationError, json.JSONDecodeError, ValueError) as exc:
            last_error = exc
        except (httpx.HTTPError, ConnectionError, TimeoutError) as exc:
            last_error = exc
        except Exception as exc:  # provider-specific errors (openai.APIError, ollama.ResponseError...)
            last_error = exc
        logger.warning(
            "structured LLM call failed (attempt %s/%s, %.1fs): %s",
            attempt,
            attempts,
            time.perf_counter() - started,
            last_error,
        )
    raise LLMError(f"LLM ({provider}) did not return valid {schema.__name__}: {last_error}")


def check_ollama() -> dict:
    """Return Ollama reachability and whether the configured model is pulled."""
    settings = get_settings()
    try:
        resp = httpx.get(f"{settings.ollama_base_url}/api/tags", timeout=3)
        resp.raise_for_status()
        models = [m.get("name", "") for m in resp.json().get("models", [])]
        wanted = settings.ollama_model
        available = any(m == wanted or m == f"{wanted}:latest" for m in models)
        return {"reachable": True, "model": wanted, "model_available": available, "models": models}
    except Exception as exc:  # noqa: BLE001 - health check must never raise
        return {"reachable": False, "model": settings.ollama_model, "model_available": False, "error": str(exc)}
