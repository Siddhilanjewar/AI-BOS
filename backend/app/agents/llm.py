"""Provider-agnostic LLM client used by every reasoning-capable agent node.

Design intent (see plan): the LLM is used ONLY for qualitative reasoning --
extraction of structured requirements from free text, writing evidence
sentences grounded in retrieved facts, and synthesizing natural-language
explanations. It never computes the deterministic numeric score (that's
app/scoring/engine.py) and every prompt is built from real DB/RAG data so the
model has nothing to "invent" evidence from.
"""
from __future__ import annotations

import abc
import json
from typing import Any

from app.core.config import get_settings

settings = get_settings()


class LLMClient(abc.ABC):
    @abc.abstractmethod
    def structured(self, system: str, user: str, json_schema: dict[str, Any]) -> dict[str, Any]:
        """Calls the LLM and returns a dict that conforms to json_schema."""
        raise NotImplementedError


class AnthropicLLMClient(LLMClient):
    def __init__(self, model: str | None = None, api_key: str | None = None):
        from langchain_anthropic import ChatAnthropic

        self._chat = ChatAnthropic(
            model=model or settings.LLM_MODEL,
            api_key=api_key or settings.ANTHROPIC_API_KEY,
            temperature=0,
            max_tokens=4096,
            timeout=settings.LLM_REQUEST_TIMEOUT_SECONDS,
            max_retries=1,
        )

    def structured(self, system: str, user: str, json_schema: dict[str, Any]) -> dict[str, Any]:
        tool = {
            "name": "emit_result",
            "description": "Emit the structured result for this task.",
            "input_schema": json_schema,
        }
        model_with_tool = self._chat.bind_tools([tool], tool_choice={"type": "tool", "name": "emit_result"})
        response = model_with_tool.invoke([
            ("system", system),
            ("human", user),
        ])
        for call in getattr(response, "tool_calls", []) or []:
            if call.get("name") == "emit_result":
                return call.get("args", {})
        # Fallback: try to parse raw content as JSON if the model didn't use the tool.
        content = response.content if isinstance(response.content, str) else str(response.content)
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"LLM did not return structured output: {content[:500]}") from exc


class _OpenAICompatibleLLMClient(LLMClient):
    """Base for any OpenAI-Chat-Completions-compatible endpoint (OpenAI
    itself, or third parties like NVIDIA's NIM API that expose the same
    tool-calling wire format)."""

    def __init__(self, model: str, api_key: str, base_url: str | None = None):
        from langchain_openai import ChatOpenAI

        self._chat = ChatOpenAI(
            model=model, api_key=api_key, base_url=base_url, temperature=0,
            timeout=settings.LLM_REQUEST_TIMEOUT_SECONDS, max_retries=1,
        )

    def structured(self, system: str, user: str, json_schema: dict[str, Any]) -> dict[str, Any]:
        tool = {
            "type": "function",
            "function": {
                "name": "emit_result",
                "description": "Emit the structured result for this task.",
                "parameters": json_schema,
            },
        }
        model_with_tool = self._chat.bind_tools(
            [tool], tool_choice={"type": "function", "function": {"name": "emit_result"}}
        )
        response = model_with_tool.invoke([
            ("system", system),
            ("human", user),
        ])
        for call in getattr(response, "tool_calls", []) or []:
            if call.get("name") == "emit_result":
                return call.get("args", {})
        # Fallback: try to parse raw content as JSON if the model didn't use the tool.
        content = response.content if isinstance(response.content, str) else str(response.content)
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"LLM did not return structured output: {content[:500]}") from exc


class OpenAILLMClient(_OpenAICompatibleLLMClient):
    def __init__(self, model: str | None = None, api_key: str | None = None):
        super().__init__(model=model or settings.OPENAI_MODEL, api_key=api_key or settings.OPENAI_API_KEY)


class NvidiaLLMClient(_OpenAICompatibleLLMClient):
    """NVIDIA's hosted NIM API (build.nvidia.com) -- OpenAI-compatible, used
    here to run Nemotron models without needing local GPU/Ollama setup."""

    def __init__(self, model: str | None = None, api_key: str | None = None, base_url: str | None = None):
        super().__init__(
            model=model or settings.NVIDIA_MODEL,
            api_key=api_key or settings.NVIDIA_API_KEY,
            base_url=base_url or settings.NVIDIA_BASE_URL,
        )


class OllamaLLMClient(LLMClient):
    """Local, free inference via Ollama -- no API key, no billing. Requires
    Ollama running locally (default http://localhost:11434) with the
    configured model already pulled (e.g. `ollama pull llama3.1`)."""

    def __init__(self, model: str | None = None, base_url: str | None = None):
        from langchain_ollama import ChatOllama

        self._chat = ChatOllama(
            model=model or settings.OLLAMA_MODEL,
            base_url=base_url or settings.OLLAMA_BASE_URL,
            temperature=0,
            client_kwargs={"timeout": settings.LLM_REQUEST_TIMEOUT_SECONDS},
        )

    def structured(self, system: str, user: str, json_schema: dict[str, Any]) -> dict[str, Any]:
        tool = {
            "type": "function",
            "function": {
                "name": "emit_result",
                "description": "Emit the structured result for this task.",
                "parameters": json_schema,
            },
        }
        # Ollama tool-calling doesn't reliably support forcing a specific tool
        # the way Anthropic/OpenAI do, so the system prompt explicitly
        # instructs the model to always call emit_result.
        system_with_instruction = (
            f"{system}\n\nYou MUST respond by calling the `emit_result` tool with the structured "
            f"result. Do not respond with plain text."
        )
        model_with_tool = self._chat.bind_tools([tool])
        response = model_with_tool.invoke([
            ("system", system_with_instruction),
            ("human", user),
        ])
        for call in getattr(response, "tool_calls", []) or []:
            if call.get("name") == "emit_result":
                return call.get("args", {})
        # Fallback: try to parse raw content as JSON if the model didn't use the tool.
        content = response.content if isinstance(response.content, str) else str(response.content)
        try:
            return json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError(f"LLM did not return structured output: {content[:500]}") from exc


class MockLLMClient(LLMClient):
    """Used by unit tests and local dev without an API key. Either returns a
    fixed canned response, delegates to a responder(system, user, schema)
    callable (useful when a test needs different shapes for different node
    calls), or falls back to a schema-shaped stub."""

    def __init__(self, canned: dict[str, Any] | None = None, responder=None):
        self.canned = canned or {}
        self.responder = responder
        self.calls: list[dict[str, Any]] = []

    def structured(self, system: str, user: str, json_schema: dict[str, Any]) -> dict[str, Any]:
        self.calls.append({"system": system, "user": user, "schema": json_schema})
        if self.responder is not None:
            return self.responder(system, user, json_schema)
        if self.canned:
            return self.canned
        return _stub_from_schema(json_schema)


def _stub_from_schema(schema: dict[str, Any]) -> Any:
    t = schema.get("type", "object")
    if t == "object":
        return {k: _stub_from_schema(v) for k, v in schema.get("properties", {}).items()}
    if t == "array":
        return []
    if t == "string":
        return ""
    if t in ("number", "integer"):
        return 0
    if t == "boolean":
        return False
    return None


_client: LLMClient | None = None


def get_llm_client() -> LLMClient:
    global _client
    if _client is not None:
        return _client
    if settings.LLM_PROVIDER == "anthropic" and settings.ANTHROPIC_API_KEY:
        _client = AnthropicLLMClient()
    elif settings.LLM_PROVIDER == "openai" and settings.OPENAI_API_KEY:
        _client = OpenAILLMClient()
    elif settings.LLM_PROVIDER == "nvidia" and settings.NVIDIA_API_KEY:
        _client = NvidiaLLMClient()
    elif settings.LLM_PROVIDER == "ollama":
        _client = OllamaLLMClient()
    else:
        _client = MockLLMClient()
    return _client


def set_llm_client(client: LLMClient) -> None:
    """Test/dev hook to inject a MockLLMClient."""
    global _client
    _client = client
