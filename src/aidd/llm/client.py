"""LLM client interfaces and implementations."""

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import List, Optional, Protocol, Sequence

from aidd.config import load_env_file


@dataclass(frozen=True)
class ChatMessage:
    role: str
    content: str


class LLMClient(Protocol):
    """Minimal chat-completion interface used by CIDD agents."""

    def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: Optional[float] = None,
        stop: Optional[Sequence[str]] = None,
    ) -> str:
        ...


class LLMConfigurationError(RuntimeError):
    """Raised when an LLM client cannot be configured."""


@dataclass
class OpenAICompatibleClient:
    """Client for OpenAI-compatible chat APIs."""

    model: str
    api_key: str
    base_url: Optional[str] = None
    default_temperature: float = 0.7

    def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: Optional[float] = None,
        stop: Optional[Sequence[str]] = None,
    ) -> str:
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise LLMConfigurationError("Install `openai` to use OpenAI-compatible LLM clients.") from exc

        client = OpenAI(api_key=self.api_key, base_url=self.base_url)
        response = client.chat.completions.create(
            model=self.model,
            messages=[{"role": msg.role, "content": msg.content} for msg in messages],
            temperature=self.default_temperature if temperature is None else temperature,
            stop=list(stop) if stop else None,
        )
        content = response.choices[0].message.content
        return content or ""


@dataclass
class AzureOpenAIClient:
    deployment: str
    api_key: str
    endpoint: str
    api_version: str = "2024-08-01-preview"
    default_temperature: float = 0.7

    def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: Optional[float] = None,
        stop: Optional[Sequence[str]] = None,
    ) -> str:
        try:
            from openai import AzureOpenAI
        except ImportError as exc:
            raise LLMConfigurationError("Install `openai` to use Azure OpenAI.") from exc

        client = AzureOpenAI(
            api_key=self.api_key,
            azure_endpoint=self.endpoint,
            api_version=self.api_version,
        )
        response = client.chat.completions.create(
            model=self.deployment,
            messages=[{"role": msg.role, "content": msg.content} for msg in messages],
            temperature=self.default_temperature if temperature is None else temperature,
            stop=list(stop) if stop else None,
        )
        content = response.choices[0].message.content
        return content or ""


@dataclass
class VolcengineArkClient(OpenAICompatibleClient):
    """DeepSeek-on-Ark client using Volcengine's OpenAI-compatible endpoint."""


class MockLLMClient:
    """Deterministic LLM for tests and dry-runs."""

    def __init__(self, responses: Optional[Sequence[str]] = None) -> None:
        self.responses: List[str] = list(responses or [])
        self.calls: List[List[ChatMessage]] = []

    def complete(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: Optional[float] = None,
        stop: Optional[Sequence[str]] = None,
    ) -> str:
        del temperature, stop
        self.calls.append(list(messages))
        if self.responses:
            return self.responses.pop(0)
        last = messages[-1].content if messages else ""
        lowered = last.lower()
        if "only return the smiles" in lowered or "valid molecule" in lowered:
            return "$$$CCO$$$"
        if "chosen smiles" in lowered or "make choices" in lowered:
            return "Mock choice. The chosen smiles is: $$$CCO$$$"
        return "Mock CIDD response"


def create_llm_client(model: str, temperature: float = 0.7) -> LLMClient:
    """Create a provider client from a CIDD-style model identifier."""

    load_env_file()

    if model.startswith("azure-"):
        deployment = model[len("azure-") :]
        api_key = os.getenv("AZURE_OPENAI_API_KEY")
        endpoint = os.getenv("AZURE_OPENAI_URL") or os.getenv("AZURE_OPENAI_ENDPOINT")
        if not api_key or not endpoint:
            raise LLMConfigurationError("AZURE_OPENAI_API_KEY and AZURE_OPENAI_URL are required.")
        return AzureOpenAIClient(
            deployment=deployment,
            api_key=api_key,
            endpoint=endpoint,
            api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-08-01-preview"),
            default_temperature=temperature,
        )

    if model.startswith("volcengine-"):
        ark_model = model[len("volcengine-") :] or os.getenv("VOLCENGINE_MODEL", "deepseek-v3-241226")
        api_key = os.getenv("VOLCENGINE_ARK_API_KEY")
        if not api_key:
            raise LLMConfigurationError("VOLCENGINE_ARK_API_KEY is required.")
        return VolcengineArkClient(
            model=ark_model,
            api_key=api_key,
            base_url=os.getenv("VOLCENGINE_BASE_URL", "https://ark.cn-beijing.volces.com/api/v3"),
            default_temperature=temperature,
        )

    if model.startswith("glm-"):
        api_key = os.getenv("GLM_API_KEY") or os.getenv("ZAI_API_KEY") or os.getenv("ZHIPUAI_API_KEY")
        if not api_key:
            raise LLMConfigurationError("GLM_API_KEY or ZAI_API_KEY is required.")
        return OpenAICompatibleClient(
            model=model,
            api_key=api_key,
            base_url=os.getenv("GLM_API_URL") or os.getenv("ZAI_API_URL") or "https://open.bigmodel.cn/api/paas/v4/",
            default_temperature=temperature,
        )

    if model.startswith("deepseek-"):
        api_key = os.getenv("DEEPSEEK_API_KEY")
        if not api_key:
            raise LLMConfigurationError("DEEPSEEK_API_KEY is required.")
        return OpenAICompatibleClient(
            model=model,
            api_key=api_key,
            base_url=os.getenv("DEEPSEEK_API_URL") or "https://api.deepseek.com",
            default_temperature=temperature,
        )

    if model.startswith("openai-"):
        api_key = os.getenv("OPENAI_API_KEY")
        if not api_key:
            raise LLMConfigurationError("OPENAI_API_KEY is required.")
        return OpenAICompatibleClient(
            model=model[len("openai-") :],
            api_key=api_key,
            base_url=os.getenv("OPENAI_API_URL"),
            default_temperature=temperature,
        )

    raise LLMConfigurationError(f"Unsupported LLM model identifier: {model}")
