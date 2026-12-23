import json
from pathlib import Path

import pytest

from tcg_shared.config import TrackedGame, TrackedSet, load_tracked_sets

REAL_CONFIG = Path(__file__).parent.parent / "config" / "tracked_sets.json"


def game(category_id=3, name="Pokemon", sets=None):
    if sets is None:
        sets = [{"group_id": 23821, "name": "Prismatic Evolutions"}]
    return {"category_id": category_id, "name": name, "sets": sets}


@pytest.fixture
def load(tmp_path):
    """Write data to a temporary config file and load it."""

    def _load(data):
        path = tmp_path / "tracked_sets.json"
        path.write_text(json.dumps(data), encoding="utf-8")
        return load_tracked_sets(path)

    return _load


def test_real_config_is_valid():
    games = load_tracked_sets(REAL_CONFIG)
    assert {g.category_id for g in games} == {3, 89}


def test_loads_games_and_sets(load):
    assert load({"games": [game()]}) == (
        TrackedGame(3, "Pokemon", (TrackedSet(23821, "Prismatic Evolutions"),)),
    )


@pytest.mark.parametrize("bad", [None, 0, -1, "3", 3.0, True])
def test_rejects_bad_ids(load, bad):
    with pytest.raises(ValueError, match=r"games\[0\]\.category_id"):
        load({"games": [game(category_id=bad)]})
    with pytest.raises(ValueError, match=r"games\[0\]\.sets\[0\]\.group_id"):
        load({"games": [game(sets=[{"group_id": bad, "name": "X"}])]})


@pytest.mark.parametrize("bad", [None, "", "  ", 5])
def test_rejects_bad_names(load, bad):
    with pytest.raises(ValueError, match=r"games\[0\]\.name"):
        load({"games": [game(name=bad)]})
    with pytest.raises(ValueError, match=r"games\[0\]\.sets\[0\]\.name"):
        load({"games": [game(sets=[{"group_id": 1, "name": bad}])]})


def test_rejects_game_without_sets(load):
    with pytest.raises(ValueError, match="'sets' must be a non-empty list"):
        load({"games": [game(sets=[])]})


@pytest.mark.parametrize("bad", [[], {}, {"games": []}, {"games": {}}, {"games": ["Pokemon"]}])
def test_rejects_wrong_structure(load, bad):
    with pytest.raises(ValueError):
        load(bad)


def test_rejects_duplicate_games(load):
    other_set = [{"group_id": 2, "name": "Other"}]
    with pytest.raises(ValueError, match=r"duplicate category_id: \[3\]"):
        load({"games": [game(), game(sets=other_set)]})


def test_rejects_duplicate_sets_even_across_games(load):
    with pytest.raises(ValueError, match=r"duplicate group_id: \[23821\]"):
        load({"games": [game(), game(category_id=89, name="Riftbound")]})


def test_rejects_invalid_json(tmp_path):
    path = tmp_path / "broken.json"
    path.write_text("{ not json", encoding="utf-8")
    with pytest.raises(ValueError):
        load_tracked_sets(path)
