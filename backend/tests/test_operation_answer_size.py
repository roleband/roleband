"""An answer's size is measured as the engine spells it, whatever it holds:
every page budget reads this one measure, so a page that holds a date or a
decimal is measured rather than refused."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from decimal import Decimal

from pydantic import BaseModel

from tracker.agents.operations.descriptor import json_size, model_size


def test_a_value_is_its_compact_utf8_bytes() -> None:
    value = {"company": "Zürich Labs", "roles": [1, 2]}
    assert json_size(value) == len('{"company":"Zürich Labs","roles":[1,2]}'.encode())
    assert json_size(value) > len(json.dumps(value, ensure_ascii=False, separators=(",", ":")))


def test_a_date_or_a_decimal_is_measured_as_its_text() -> None:
    at = datetime(2026, 12, 20, 9, tzinfo=UTC)
    assert json_size({"seen": at, "on": date(2026, 12, 20), "pay": Decimal("1.5")}) == len(
        f'{{"seen":"{at}","on":"2026-12-20","pay":"1.5"}}'.encode()
    )


def test_a_model_is_its_json_answer() -> None:
    class Row(BaseModel):
        title: str
        seen: datetime

    row = Row(title="Staff PM · 北京", seen=datetime(2026, 12, 20, tzinfo=UTC))
    assert model_size(row) == len(row.model_dump_json().encode())
