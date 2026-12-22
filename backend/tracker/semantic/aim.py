"""The person's aim sentence and the vector that ranks by it.

The one reader and writer of both. The sentence is the person's own words and
is kept whatever state the ranking model is in: it lives with their levels
(`settings_store.PERSONA_PROFILE_KEY`). The vector is derived from it and may be
missing: it lives in a record of its own that names the sentence, model and tier
it was made from, and is served only while all three still hold. So a sentence
saved before the model has downloaded waits for its vector, and a vector never
ranks by words the person has replaced or cleared.

Vector record: {"statement": str, "model": str, "tier": str, "vector": [...]},
or {} for none.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from tracker.config import get_settings
from tracker.db.models import AppSetting
from tracker.scope import first_setup
from tracker.semantic import provision
from tracker.semantic.embed import embed_query_with_tier
from tracker.settings_store import (
    PERSONA_PROFILE_KEY,
    get_persona_profile,
    set_persona_profile,
    set_setting_dict,
)

logger = logging.getLogger(__name__)

VECTOR_KEY = "intent_embedding"


@dataclass(frozen=True)
class Aim:
    #: As saved, "" when there is none.
    sentence: str
    #: Its vector in the space `jobs.embedding` is in now, or None.
    vector: list[float] | None


async def read(session: AsyncSession) -> Aim:
    """The sentence and its vector.

    A saved "" is an answer: only a profile that never held a sentence falls
    back to the one named in the vector record, where an install without levels
    can still have its only copy.

    One statement for both rows, since every ranked list asks, and as committed
    now, past what a long-lived session holds."""
    rows = await session.scalars(
        select(AppSetting)
        .where(AppSetting.key.in_((PERSONA_PROFILE_KEY, VECTOR_KEY)))
        .execution_options(populate_existing=True)
    )
    stored = {row.key: row.value for row in rows if isinstance(row.value, dict)}
    saved = stored.get(PERSONA_PROFILE_KEY, {}).get("intent_statement")
    record = stored.get(VECTOR_KEY, {})
    named = record.get("statement")
    named = named.strip() if isinstance(named, str) else ""
    sentence = saved.strip() if isinstance(saved, str) else named
    return Aim(sentence, _current_vector(record) if sentence and sentence == named else None)


async def read_aim(session: AsyncSession) -> str:
    return (await read(session)).sentence


async def aim_vector(session: AsyncSession) -> list[float] | None:
    return (await read(session)).vector


async def save_aim(session: AsyncSession, sentence: str) -> str:
    """Save the sentence, trimmed, and its vector when the model is ready.
    "" clears both. Encodes only when no current vector exists for these words,
    so saving them again costs no model load. Commits nothing.

    Takes first setup's lock, as every write of the levels beside the sentence
    does, so neither save puts back what the other replaced."""
    await first_setup.lock(session)
    sentence, before = sentence.strip(), await read(session)
    profile = await get_persona_profile(session) or {}
    if profile.get("intent_statement") != sentence and (sentence or before.sentence):
        await set_persona_profile(session, {**profile, "intent_statement": sentence})
    if not sentence:
        if (await session.get(AppSetting, VECTOR_KEY)) is not None:
            await store_vector(session, "", [], None)
    elif sentence != before.sentence or before.vector is None:
        await store_vector(session, sentence, *await embed_query_with_tier(sentence))
    return sentence


async def refresh_aim_vector(session: AsyncSession) -> bool:
    """Make the sentence's vector if it has no current one; whether it did.

    Run wherever the model may have become ready or changed. With nothing to do
    it costs one read and loads no model. Commits nothing; the caller
    commits at once, because a write holds first setup's lock."""
    aim = await read(session)
    sentence = aim.sentence
    if not sentence or aim.vector is not None:
        return False
    vector, tier = await embed_query_with_tier(sentence)
    if not vector:
        return False
    # Encoding takes a moment, and the person may have saved other words in it.
    await first_setup.lock(session)
    if await read_aim(session) != sentence:
        return False
    await store_vector(session, sentence, vector, tier)
    logger.info("embedded the aim sentence")
    return True


async def store_vector(session: AsyncSession, sentence: str, vector: list[float], tier: str | None) -> None:
    """Write the vector record; without a sentence or a vector it is emptied.
    `tier` is the encoder's own, never the active one read afterwards."""
    value = {
        "statement": sentence,
        "model": get_settings().embedding_model,
        "tier": tier,
        "vector": vector,
    } if sentence and vector else {}
    await set_setting_dict(session, VECTOR_KEY, value)


def _current_vector(record: dict) -> list[float] | None:
    """A record that names no tier was made at the one the machine detected, so
    it counts as current."""
    vector, tier = record.get("vector"), record.get("tier")
    if (
        record.get("model") != get_settings().embedding_model
        or (tier is not None and tier != _active_tier())
        or not isinstance(vector, list)
        or not vector
        or not all(isinstance(x, (int, float)) for x in vector)
    ):
        return None
    return [float(x) for x in vector]


def _active_tier() -> str | None:
    """The tier the encoder would load now, or None if unknowable: reading a
    setting must not fail because the tier decision file cannot be read, nor
    make the decision, which `resolve_tier` would write."""
    try:
        decided = provision.read_decision()
        return decided["tier"] if decided else provision.would_resolve(None)
    except Exception:  # noqa: BLE001 - observational only; never blocks a settings read
        return None
