"""Seed tenants, users, and sample documents into the configured database."""

from __future__ import annotations

import asyncio

from enterprise_assistant.config.settings import get_settings
from enterprise_assistant.infrastructure.database.engine import (
    create_engine,
    create_schema,
    session_factory,
)
from enterprise_assistant.infrastructure.database.repositories.audit_directory import (
    SqlDirectoryRepository,
)
from enterprise_assistant.security.authentication import DevDirectory


async def main() -> None:
    s = get_settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    engine = create_engine(s.effective_database_url)
    await create_schema(engine)
    repo = SqlDirectoryRepository(session_factory(engine))
    directory = DevDirectory.load(s.dev_users_path)
    for t in directory.tenants:
        await repo.upsert_tenant(t)
    for u in directory.users:
        await repo.upsert_user(u)
    await engine.dispose()
    print(f"Seeded {len(directory.tenants)} tenants and {len(directory.users)} users.")


if __name__ == "__main__":
    asyncio.run(main())
