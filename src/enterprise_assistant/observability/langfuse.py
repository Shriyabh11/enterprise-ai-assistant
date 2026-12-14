"""Langfuse integration port + optional adapter.

When ``LANGFUSE_PUBLIC_KEY`` and ``LANGFUSE_SECRET_KEY`` are unset, ``build_langfuse_sink``
returns a no-op sink so offline runs and tests work without external services.
"""

from __future__ import annotations

import logging
from typing import Any

from enterprise_assistant.config.settings import Settings
from enterprise_assistant.harness.events import EventSink, ExecutionEvent, NullSink

log = logging.getLogger(__name__)


class LangfuseEventSink:
    """Forwards ExecutionEvents to Langfuse if configured."""

    def __init__(self, client: Any) -> None:
        self._client = client

    def emit(self, event: ExecutionEvent) -> None:
        try:
            trace_fn = getattr(self._client, "trace", None)
            if callable(trace_fn):
                trace_fn(
                    id=event.run_id,
                    name=f"{event.type.value}:{event.name}" if event.name else event.type.value,
                    user_id=event.user_id,
                    metadata={
                        "tenant_id": event.tenant_id,
                        "request_id": event.request_id,
                        "agent": event.agent,
                        "status": event.status,
                        "latency_ms": event.latency_ms,
                        **event.attributes,
                    },
                )
        except Exception:  # noqa: BLE001
            log.debug("langfuse emit failed", exc_info=True)


def build_langfuse_sink(settings: Settings) -> EventSink:
    if not (settings.langfuse_public_key and settings.langfuse_secret_key):
        return NullSink()
    try:
        from langfuse import Langfuse  # type: ignore[import-not-found]

        client = Langfuse(
            public_key=settings.langfuse_public_key,
            secret_key=settings.langfuse_secret_key,
            host=settings.langfuse_host or None,
        )
        return LangfuseEventSink(client)
    except Exception:  # noqa: BLE001
        log.warning("langfuse configured but client could not be initialized; using NullSink")
        return NullSink()
