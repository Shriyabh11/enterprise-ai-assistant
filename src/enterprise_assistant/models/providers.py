"""Provider-independent model construction. The ONLY place that names providers.

Spec format ``provider:model``. SDK imports are lazy and optional, and a missing API key only
fails when that provider's model is actually built, so offline tests never need keys.
"""

from __future__ import annotations

from dataclasses import dataclass

from langchain_core.language_models.chat_models import BaseChatModel

from enterprise_assistant.config.settings import Settings
from enterprise_assistant.domain.exceptions import ModelConfigurationError

PROVIDERS = ("fake", "openai", "anthropic", "openrouter")


@dataclass(frozen=True)
class ModelSpec:
    provider: str
    model: str

    @classmethod
    def parse(cls, spec: str) -> ModelSpec:
        spec = spec.strip()
        if spec == "fake":
            return cls("fake", "fake")
        provider, sep, model = spec.partition(":")
        if not sep or not model or provider not in PROVIDERS:
            raise ModelConfigurationError(
                f"invalid model spec {spec!r}; expected 'fake' or '<provider>:<model>' "
                f"with provider in {PROVIDERS}"
            )
        return cls(provider, model)

    def __str__(self) -> str:
        return "fake" if self.provider == "fake" else f"{self.provider}:{self.model}"


def build_chat_model(spec: ModelSpec, settings: Settings) -> BaseChatModel:
    if spec.provider == "fake":
        from enterprise_assistant.models.fake_model import FakeChatModel

        return FakeChatModel()
    try:
        if spec.provider == "openai":
            _need(settings.openai_api_key, "OPENAI_API_KEY", spec)
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                model=spec.model, api_key=settings.openai_api_key,  # type: ignore[arg-type]
                temperature=settings.model_temperature, timeout=settings.model_timeout_s, max_retries=0,
            )
        if spec.provider == "openrouter":
            _need(settings.openrouter_api_key, "OPENROUTER_API_KEY", spec)
            from langchain_openai import ChatOpenAI

            return ChatOpenAI(
                model=spec.model, api_key=settings.openrouter_api_key,  # type: ignore[arg-type]
                base_url=settings.openrouter_base_url, temperature=settings.model_temperature,
                timeout=settings.model_timeout_s, max_retries=0,
            )
        if spec.provider == "anthropic":
            _need(settings.anthropic_api_key, "ANTHROPIC_API_KEY", spec)
            from langchain_anthropic import ChatAnthropic

            return ChatAnthropic(
                model=spec.model, api_key=settings.anthropic_api_key,  # type: ignore[arg-type,call-arg]
                temperature=settings.model_temperature, timeout=settings.model_timeout_s, max_retries=0,
            )
    except ImportError as exc:
        raise ModelConfigurationError(
            f"provider package for {spec.provider!r} is not installed "
            f"(install the 'providers' extra: uv sync --extra providers)"
        ) from exc
    raise ModelConfigurationError(f"unsupported provider {spec.provider!r}")


def _need(key: str, env: str, spec: ModelSpec) -> None:
    if not key:
        raise ModelConfigurationError(f"{env} is required to use model {spec}")
