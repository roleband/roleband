"""What the person told their assistants about themselves, for the person: to
read, correct, pin, take from assistants and delete. An assistant reads and
writes the same entries under `/api/agent/v1/told`."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.agents import told
from tracker.api.deps import SessionDep
from tracker.api.errors import ErrorCode, api_error
from tracker.api.schemas.told import (
    ToldChange,
    ToldCorrection,
    ToldDeleted,
    ToldEarlier,
    ToldItem,
    ToldResponse,
    ToldRole,
)

router = APIRouter(tags=["told"])


def _gone() -> HTTPException:
    return api_error(404, ErrorCode.TOLD_NOT_FOUND, "no such entry")


async def _everything(session: AsyncSession) -> ToldResponse:
    leading, behind = await told.shelf(session, hidden=True)
    return ToldResponse(items=[
        ToldItem(
            id=entry.id, words=entry.words, topic=entry.topic, told_at=entry.told_at, told_at_exact=entry.told_at_exact,
            pinned=entry.pinned, hidden=entry.hidden_at is not None, made_by=entry.made_by, host=entry.host,  # type: ignore[arg-type]
            role=ToldRole(job_id=entry.job_id, title=entry.role_title, company=entry.role_company)
            if entry.job_id is not None or entry.role_title is not None else None,
            earlier=[ToldEarlier(words=older.words, told_at=older.told_at) for older in behind.get(entry.id, ())],
        )
        for entry in leading
    ])


@router.get("/api/told", response_model=ToldResponse)
async def told_everything(session: SessionDep) -> ToldResponse:
    return await _everything(session)


@router.put("/api/told/{entry_id}", response_model=ToldResponse)
async def correct_told(entry_id: int, payload: ToldCorrection, session: SessionDep) -> ToldResponse:
    """Correct an entry: the new words lead, and the old ones stay behind them."""
    try:
        await told.correct(session, entry_id, payload.words, datetime.now(UTC))
    except told.UnknownEntry as err:
        raise _gone() from err
    await session.commit()
    return await _everything(session)


@router.patch("/api/told/{entry_id}", response_model=ToldResponse)
async def change_told(entry_id: int, payload: ToldChange, session: SessionDep) -> ToldResponse:
    """Pin an entry, or give one an assistant forgot back to the assistants."""
    try:
        await told.change(session, entry_id, pinned=payload.pinned, hidden=payload.hidden, now=datetime.now(UTC))
    except told.UnknownEntry as err:
        raise _gone() from err
    await session.commit()
    return await _everything(session)


@router.delete("/api/told/{entry_id}", response_model=ToldResponse)
async def delete_told(entry_id: int, session: SessionDep) -> ToldResponse:
    """Delete an entry for good, with everything it replaced."""
    try:
        await told.remove(session, entry_id)
    except told.UnknownEntry as err:
        raise _gone() from err
    await session.commit()
    return await _everything(session)


@router.delete("/api/told", response_model=ToldDeleted)
async def delete_everything_told(session: SessionDep) -> ToldDeleted:
    deleted = await told.remove_all(session)
    await session.commit()
    return ToldDeleted(deleted=deleted)
