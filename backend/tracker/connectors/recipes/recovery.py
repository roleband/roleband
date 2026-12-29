"""Candidates from the signed recovery catalog, compiled by the recipe engine."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, replace
from urllib.parse import urlsplit

from tracker.connectors.recipes.compiler import ExecutablePlan, compile_recipe

CATALOG_LIMIT = 256 * 1024
MAX_RECOVERY_PAGES = 4
MAX_RECOVERY_POSTINGS = 500
_SLUG = re.compile(r"[a-z0-9][a-z0-9_-]{0,63}", re.ASCII)


@dataclass(frozen=True)
class RecoveryRecipe:
    company: str
    adapter: str
    board_token: str
    board_region: str | None
    revision: str
    plan: ExecutablePlan


def compile_catalog(content: bytes) -> tuple[RecoveryRecipe, ...]:
    if len(content) > CATALOG_LIMIT:
        raise ValueError("the recovery catalog exceeds its byte limit")
    document = json.loads(content)
    if (
        not isinstance(document, dict)
        or set(document) != {"format", "routes"}
        or type(document["format"]) is not int
        or document["format"] != 1
        or not isinstance(routes := document["routes"], list)
        or len(routes) > 100
    ):
        raise ValueError("unsupported recovery catalog format")

    candidates: list[RecoveryRecipe] = []
    identities: set[tuple[str, str, str, str | None, str]] = set()
    for route in routes:
        if not isinstance(route, dict) or set(route) != {
            "company", "adapter", "board_token", "board_region", "recipe",
        }:
            raise ValueError("a recovery route must name its exact binding and recipe")
        company, adapter = route["company"], route["adapter"]
        board, region = route["board_token"], route["board_region"]
        if (
            not all(isinstance(value, str) and _SLUG.fullmatch(value) for value in (company, adapter))
            or not isinstance(board, str)
            or not 1 <= len(board) <= 512
            or (region is not None and (not isinstance(region, str) or not _SLUG.fullmatch(region)))
        ):
            raise ValueError("invalid recovery binding")
        plan = compile_recipe(route["recipe"])
        url = urlsplit(plan.start_url)
        if (
            url.scheme != "https"
            or url.netloc != url.hostname
            or plan.domains != (url.hostname,)
            or not url.path.startswith("/")
            or url.fragment
            or any(part in {".", ".."} for part in url.path.split("/"))
            or "%" in url.path
        ):
            raise ValueError("a recovery recipe must use one exact HTTPS host and listing path")
        if plan.pagination and (
            plan.pagination["mode"] not in {"page_number", "offset"}
            or plan.pagination["max_pages"] > MAX_RECOVERY_PAGES
        ):
            raise ValueError("a recovery recipe may only page the reviewed listing path within its budget")
        key = (company, adapter, board, region, plan.recipe_id)
        if key in identities:
            raise ValueError("duplicate recovery recipe for one binding")
        identities.add(key)
        revision = hashlib.sha256(json.dumps(route, sort_keys=True).encode()).hexdigest()
        candidates.append(RecoveryRecipe(
            company, adapter, board, region, revision, replace(plan, pinned_route=True),
        ))
    return tuple(candidates)
