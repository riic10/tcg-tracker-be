"""Loads the list of games and sets the ingest tracks.

The list is a JSON file in the repo. Any mistake in it raises ``ValueError``:
skipping a bad entry would quietly leave a gap in that set's price history.
"""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from tcg_shared.keys import require_id


@dataclass(frozen=True)
class TrackedSet:
    group_id: int
    name: str


@dataclass(frozen=True)
class TrackedGame:
    category_id: int
    name: str
    sets: tuple[TrackedSet, ...]


def load_tracked_sets(path: str | Path) -> tuple[TrackedGame, ...]:
    """Read and validate the tracked-sets file."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    games = tuple(
        _parse_game(entry, f"games[{i}]")
        for i, entry in enumerate(_require_list(data, "games", "file"))
    )
    _reject_duplicates("category_id", [g.category_id for g in games])
    # Checked across all games: rows are keyed SET#{group_id}, with no game in the key.
    _reject_duplicates("group_id", [s.group_id for g in games for s in g.sets])
    return games


def _parse_game(entry: Any, where: str) -> TrackedGame:
    sets = _require_list(entry, "sets", where)
    return TrackedGame(
        category_id=require_id(f"{where}.category_id", entry.get("category_id")),
        name=_require_name(entry, where),
        sets=tuple(_parse_set(s, f"{where}.sets[{i}]") for i, s in enumerate(sets)),
    )


def _parse_set(entry: Any, where: str) -> TrackedSet:
    _require_object(entry, where)
    return TrackedSet(
        group_id=require_id(f"{where}.group_id", entry.get("group_id")),
        name=_require_name(entry, where),
    )


def _require_object(entry: Any, where: str) -> None:
    if not isinstance(entry, dict):
        raise ValueError(f"{where} must be a JSON object, got {entry!r}")


def _require_list(entry: Any, field: str, where: str) -> list[Any]:
    _require_object(entry, where)
    value = entry.get(field)
    if not isinstance(value, list) or not value:
        raise ValueError(f"{where}: {field!r} must be a non-empty list, got {value!r}")
    return value


def _require_name(entry: dict[str, Any], where: str) -> str:
    name = entry.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(f"{where}.name must be a non-blank string, got {name!r}")
    return name


def _reject_duplicates(field: str, ids: list[int]) -> None:
    duplicates = sorted({i for i in ids if ids.count(i) > 1})
    if duplicates:
        raise ValueError(f"duplicate {field}: {duplicates}")
