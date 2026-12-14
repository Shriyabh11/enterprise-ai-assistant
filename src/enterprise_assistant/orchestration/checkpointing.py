"""SQLite checkpointing for LangGraph (short-term execution state, per tenant:conversation).

Separated from:
1. Application conversation history (``SqlConversationRepository``).
2. Long-term user memory (``SqlMemoryStore``).

Production note: swap ``AsyncSqliteSaver`` for ``AsyncPostgresSaver`` behind ``CheckpointerFactory``.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from langgraph.checkpoint.base import BaseCheckpointSaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver


@asynccontextmanager
async def open_sqlite_checkpointer(db_path: Path) -> AsyncIterator[BaseCheckpointSaver]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    async with AsyncSqliteSaver.from_conn_string(str(db_path)) as saver:
        await saver.setup()
        yield saver
