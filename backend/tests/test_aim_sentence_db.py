"""The aim sentence, from the save to the ranking it feeds.

Only the encoder is replaced, below `embed_query`, so a missing model is the
real `ModelNotReady` and each case drives the routes, the model's warm-up and
the scan's own embedding pass."""

from types import SimpleNamespace

import pytest
import pytest_asyncio

from tests.factories import make_job
from tracker.agents.operations import picks
from tracker.config import get_settings
from tracker.db.models import AppSetting
from tracker.semantic import aim, embed, provision
from tracker.workflows import post_passes
from tracker.workflows.profile_inference_pass import load_world_signals

pytestmark = [pytest.mark.asyncio, pytest.mark.usefixtures("no_escape", "scratch_scope")]

AIM = "Lead product for climate software"
OLD_AIM = "Run a payments team"


class _Model:
    """The encoder, absent until `ready`."""

    def __init__(self) -> None:
        self.ready = False
        self.tier = provision.resolve_tier()
        self.encoded: list[str] = []

    def load(self):
        if not self.ready:
            raise provision.ModelNotReady("not downloaded")
        return self

    def open(self):
        pass

    def encode(self, texts, *, kind):
        assert kind == "query"
        self.encoded.extend(texts)
        return [_vector() for _ in texts]


def _vector() -> list[float]:
    return [1.0] + [0.0] * (get_settings().embedding_dim - 1)


@pytest.fixture
def model(monkeypatch):
    fake = _Model()

    async def noop(*_args, **_kwargs):
        return None

    def download(*_args, **_kwargs):
        fake.ready = True

    monkeypatch.setattr(embed, "get_model", fake.load)
    monkeypatch.setattr(embed, "PACKAGED", False)
    monkeypatch.setattr(embed, "_reconcile_tier", noop)
    monkeypatch.setattr(embed, "_record_provenance", noop)
    monkeypatch.setattr(embed.provision, "ensure_artifacts", download)
    monkeypatch.setattr(post_passes, "reconcile_tier", noop)
    return fake


@pytest_asyncio.fixture
async def role(db_session):
    db_session.add(make_job("aim-1", status="open", in_scope=True, embedding=_vector()))
    await db_session.commit()


async def _save(client, sentence: str) -> None:
    answer = await client.put("/api/settings/intent", json={"intent_statement": sentence})
    assert answer.status_code == 200
    assert answer.json() == {"intent_statement": sentence}


async def _shown(client) -> tuple[str, str | None, bool]:
    """The sentence in Settings, on the ranking card, and whether roles rank."""
    profile = (await client.get("/api/profile")).json()
    fit = (await client.get("/api/intelligence/fit")).json()
    return profile["intent_statement"], fit["intent_statement"], fit["ranked"]


async def _embedding_pass(session) -> None:
    await post_passes._pass_embeddings(SimpleNamespace(
        session=session, touched_ids=[], settings=SimpleNamespace(embedding_budget_seconds=60.0),
    ))
    await session.commit()


def _record(sentence: str, *, tier: str | None = None) -> AppSetting:
    return AppSetting(key="intent_embedding", value={
        "statement": sentence, "model": get_settings().embedding_model,
        "tier": tier or provision.resolve_tier(), "vector": _vector(),
    })


def _other_tier_of(tier: str) -> str:
    return "int8" if tier == "fp32" else "fp32"


def _other_tier() -> str:
    return _other_tier_of(provision.resolve_tier())


async def test_a_sentence_saved_before_the_model_is_ready_ranks_once_it_loads(api_client, role, model):
    await _save(api_client, AIM)
    assert await _shown(api_client) == (AIM, AIM, False)

    await embed.warm_model()

    assert await _shown(api_client) == (AIM, AIM, True)


async def test_a_scan_ranks_a_sentence_the_warm_up_did_not_see(api_client, db_session, role, model):
    await _save(api_client, AIM)
    model.ready = True

    await _embedding_pass(db_session)
    assert await _shown(api_client) == (AIM, AIM, True)

    # The next scan finds the vector current and loads no model for it.
    await _embedding_pass(db_session)
    assert model.encoded == [AIM]


async def test_a_sentence_changed_while_the_model_is_missing_stops_the_old_one_ranking(
    api_client, db_session, role, model,
):
    db_session.add_all([
        AppSetting(key="persona_profile", value={"intent_statement": OLD_AIM}), _record(OLD_AIM),
    ])
    await db_session.commit()
    assert await _shown(api_client) == (OLD_AIM, OLD_AIM, True)

    await _save(api_client, AIM)
    assert await _shown(api_client) == (AIM, AIM, False)


@pytest.mark.parametrize("profile", [None, {"intent_statement": OLD_AIM}])
async def test_a_cleared_sentence_stays_cleared_when_its_vector_is_from_another_model(
    api_client, db_session, role, model, profile,
):
    model.ready = True
    db_session.add(_record(OLD_AIM, tier=_other_tier()))
    if profile is not None:
        db_session.add(AppSetting(key="persona_profile", value=profile))
    await db_session.commit()

    await _save(api_client, "")
    await _embedding_pass(db_session)

    assert await _shown(api_client) == ("", None, False)
    assert model.encoded == []


async def test_a_sentence_kept_only_beside_its_vector_is_read_everywhere(api_client, db_session, role, model):
    """An install that never saved levels has the sentence in the vector's
    record alone."""
    db_session.add(_record(AIM))
    await db_session.commit()

    assert await _shown(api_client) == (AIM, AIM, True)
    assert (await load_world_signals(db_session)).intent_statement == AIM
    assert (await picks.status(db_session, pursuits=False)).known.aim == AIM


async def test_saving_levels_later_keeps_the_sentence(api_client, db_session, role, model):
    await _save(api_client, AIM)

    answer = await api_client.put("/api/settings", json={
        "enabled_role_groups": ["product_management"], "enabled_seniority_bands": [],
        "experience_stage": "senior", "target_stage": "staff",
    })
    assert answer.status_code == 200

    profile = (await api_client.get("/api/profile")).json()
    assert profile["profile"] == {
        "experience_stage": "senior", "target_stage": "staff", "intent_statement": AIM,
    }


@pytest.mark.parametrize(("change", "ranks"), [
    ({}, True),
    # Made before tiers were recorded, at the one the machine detected.
    ({"tier": None}, True),
    ({"tier": "other"}, False),
    ({"model": "some-old-model"}, False),
    ({"statement": OLD_AIM}, False),
    ({"vector": []}, False),
    ({"vector": ["x"]}, False),
])
async def test_only_a_vector_of_this_sentence_in_the_active_space_ranks(db_session, change, ranks):
    row = _record(AIM)
    row.value = {**row.value, **change}
    if change.get("tier") == "other":
        row.value = {**row.value, "tier": _other_tier()}
    db_session.add_all([AppSetting(key="persona_profile", value={"intent_statement": AIM}), row])
    await db_session.commit()

    assert await aim.aim_vector(db_session) == (_vector() if ranks else None)


async def test_words_saved_while_a_vector_is_being_made_are_not_overwritten(
    db_session, scratch_scope, monkeypatch,
):
    db_session.add(AppSetting(key="persona_profile", value={"intent_statement": OLD_AIM}))
    await db_session.commit()

    async def encode(sentence):
        if sentence == OLD_AIM:
            async with scratch_scope() as other:
                await aim.save_aim(other, AIM)
        return _vector(), provision.resolve_tier()

    monkeypatch.setattr(aim, "embed_query_with_tier", encode)

    assert await aim.refresh_aim_vector(db_session) is False
    await db_session.commit()
    assert await aim.read_aim(db_session) == AIM
    assert await aim.aim_vector(db_session) == _vector()


@pytest.mark.parametrize("save", [True, False])
async def test_a_vector_made_as_the_tier_switches_is_not_taken_for_one_of_the_new_tier(
    db_session, model, monkeypatch, save,
):
    """The person picks the other model size while the sentence is encoding."""
    model.ready = True
    encode = model.encode

    def switched(texts, *, kind):
        vectors = encode(texts, kind=kind)
        monkeypatch.setattr(provision, "read_decision", lambda: {"tier": _other_tier_of(model.tier)})
        return vectors

    monkeypatch.setattr(model, "encode", switched)
    if save:
        await aim.save_aim(db_session, AIM)
    else:
        db_session.add(AppSetting(key="persona_profile", value={"intent_statement": AIM}))
        await db_session.commit()
        await aim.refresh_aim_vector(db_session)
    await db_session.commit()

    assert model.encoded == [AIM]
    assert await aim.aim_vector(db_session) is None, "it is ranked by only in the space it was made in"


async def test_reading_the_vector_decides_no_tier(db_session, monkeypatch, tmp_path):
    db_session.add(_record(AIM))
    await db_session.commit()
    decision = tmp_path / "provision.json"
    monkeypatch.setattr(provision, "_decision_path", lambda: decision)

    await aim.aim_vector(db_session)

    assert not decision.exists()
