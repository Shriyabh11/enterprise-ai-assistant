"""Model factory: settings -> {main, backup, router} chat models.

Retries are deliberately disabled inside provider SDKs (``max_retries=0``); retry policy lives
in the harness so it is uniform, observable and testable.
"""

from __future__ import annotations

from langchain_core.language_models.chat_models import BaseChatModel

from enterprise_assistant.config.settings import Settings
from enterprise_assistant.models.providers import ModelSpec, build_chat_model


def build_models(settings: Settings) -> dict[str, BaseChatModel]:
    models = {"main": build_chat_model(ModelSpec.parse(settings.model_main), settings)}
    if settings.model_backup:
        models["backup"] = build_chat_model(ModelSpec.parse(settings.model_backup), settings)
    if settings.model_router:
        models["router"] = build_chat_model(ModelSpec.parse(settings.model_router), settings)
    return models
