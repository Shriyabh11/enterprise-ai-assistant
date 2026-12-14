"""Long-term user memory endpoints (scoped by authenticated tenant + user)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Response

from enterprise_assistant.api.dependencies import get_container, get_current_context
from enterprise_assistant.api.schemas.common import MemoryCreateRequest, MemoryDTO
from enterprise_assistant.application.container import AppContainer
from enterprise_assistant.domain.entities import TenantContext

router = APIRouter(prefix="/v1/memory", tags=["memory"])


@router.get("", response_model=list[MemoryDTO])
async def list_memories(
    ctx: TenantContext = Depends(get_current_context),
    container: AppContainer = Depends(get_container),
) -> list[MemoryDTO]:
    items = await container.memory_service.list(ctx)
    return [
        MemoryDTO(id=m.id, content=m.content, created_at=m.created_at, updated_at=m.updated_at)
        for m in items
    ]


@router.post("", response_model=MemoryDTO, status_code=201)
async def save_memory(
    body: MemoryCreateRequest,
    ctx: TenantContext = Depends(get_current_context),
    container: AppContainer = Depends(get_container),
) -> MemoryDTO:
    m = await container.memory_service.save(ctx, body.content)
    return MemoryDTO(id=m.id, content=m.content, created_at=m.created_at, updated_at=m.updated_at)


@router.delete("/{memory_id}", status_code=204)
async def delete_memory(
    memory_id: str,
    ctx: TenantContext = Depends(get_current_context),
    container: AppContainer = Depends(get_container),
) -> Response:
    await container.memory_service.delete(ctx, memory_id)
    return Response(status_code=204)
