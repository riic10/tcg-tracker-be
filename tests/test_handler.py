from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from tcg_ingest import handler
from tcg_ingest.handler import IngestError, run
from tcg_ingest.store import read_last_update
from tcg_shared.config import TrackedGame, TrackedSet
from tcg_shared.keys import card_key, card_meta_key, game_key, price_key, set_key

UPDATED = datetime(2026, 12, 23, 20, 6, 5, tzinfo=UTC)
GAMES = (
    TrackedGame(3, "Pokemon", (TrackedSet(31, "First"), TrackedSet(32, "Second"))),
    TrackedGame(89, "Riftbound", (TrackedSet(891, "Origins"),)),
)


class FakeClient:
    """Stands in for TCGCSV. Each set has one card, whose ID is the set's ID times 10."""

    def __init__(self, updated=UPDATED, price="2.00", broken=(), unpriced=()):
        self.updated, self.price = updated, Decimal(price)
        self.broken, self.unpriced = broken, unpriced
        self.downloads = []

    def last_updated(self):
        return self.updated

    def groups(self, category_id):
        if category_id in self.broken:
            raise ConnectionError("TCGCSV is down")
        return [
            {
                "groupId": tracked.group_id,
                "categoryId": category_id,
                "name": tracked.name,
                "publishedOn": "2026-01-01T00:00:00",
            }
            for game in GAMES
            if game.category_id == category_id
            for tracked in game.sets
        ]

    def products(self, category_id, group_id):
        self.downloads.append(group_id)
        if group_id in self.broken:
            raise ConnectionError("TCGCSV is down")
        return [
            {
                "productId": group_id * 10,
                "groupId": group_id,
                "categoryId": category_id,
                "name": "A card",
                "extendedData": [{"name": "Rarity", "value": "Common"}],
            },
            {"productId": 1, "name": "Booster box", "extendedData": []},
        ]

    def prices(self, category_id, group_id):
        if group_id in self.unpriced:
            return []
        return [
            {
                "productId": product_id,
                "subTypeName": "Normal",
                "marketPrice": self.price,
                "lowPrice": self.price,
            }
            for product_id in (group_id * 10, 1)
        ]


def get(table, key):
    return table.get_item(Key={"pk": key[0], "sk": key[1]}).get("Item")


def test_saves_every_tracked_set(table):
    assert run(FakeClient(), table, GAMES) == {"status": "saved", "cards": 3}
    assert get(table, game_key(89))["name"] == "Riftbound"
    assert get(table, set_key(3, 32))["name"] == "Second"
    assert get(table, card_key(31, 310))["priceDate"] == "2026-12-23"
    assert get(table, card_meta_key(310))["name"] == "A card"
    assert get(table, price_key(310, date(2026, 12, 23)))["prices"]["Normal"]["market"] == 2
    assert get(table, card_meta_key(1)) is None  # the booster box
    assert read_last_update(table) == UPDATED


def test_skips_an_update_it_already_saved(table):
    run(FakeClient(), table, GAMES)
    again = FakeClient()
    assert run(again, table, GAMES) == {"status": "skipped", "cards": 0}
    assert again.downloads == []


def test_force_runs_anyway(table):
    run(FakeClient(), table, GAMES)
    assert run(FakeClient(), table, GAMES, force=True)["status"] == "saved"


def test_works_out_the_change_from_7_days_earlier(table):
    run(FakeClient(updated=datetime(2026, 12, 16, 20, tzinfo=UTC), price="2.00"), table, GAMES)
    run(FakeClient(price="2.50"), table, GAMES)
    assert get(table, card_key(31, 310))["change7d"] == {"Normal": Decimal("25.0")}


def test_one_failed_set_does_not_stop_the_others(table):
    with pytest.raises(IngestError, match=r"Saved 2 cards, but these failed: Pokemon: First$"):
        run(FakeClient(broken=[31]), table, GAMES)
    assert get(table, card_meta_key(310)) is None
    assert get(table, card_meta_key(320))
    assert get(table, card_meta_key(8910))


def test_one_failed_game_does_not_stop_the_others(table):
    with pytest.raises(IngestError, match="Pokemon: First, Pokemon: Second"):
        run(FakeClient(broken=[3]), table, GAMES)
    assert get(table, card_meta_key(8910))


def test_tries_again_after_a_failure(table):
    with pytest.raises(IngestError):
        run(FakeClient(broken=[31]), table, GAMES)
    assert read_last_update(table) is None
    assert run(FakeClient(), table, GAMES) == {"status": "saved", "cards": 3}


def test_a_set_missing_from_tcgcsv_counts_as_failed(table):
    games = (TrackedGame(3, "Pokemon", (TrackedSet(999, "Typo"), TrackedSet(31, "First"))),)
    with pytest.raises(IngestError, match=r"Saved 1 cards.*Pokemon: Typo$"):
        run(FakeClient(), table, games)


def test_a_set_without_prices_is_left_out(table):
    assert run(FakeClient(unpriced=[891]), table, GAMES)["cards"] == 2
    assert get(table, set_key(89, 891)) is None
    assert get(table, game_key(89)) is None


@pytest.mark.parametrize(
    ("event", "status"),
    [({}, "skipped"), ({"force": False}, "skipped"), ({"force": True}, "saved")],
)
def test_lambda_handler(table, monkeypatch, tmp_path, event, status):
    config = tmp_path / "sets.json"
    config.write_text(
        '{"games": [{"category_id": 3, "name": "Pokemon",'
        ' "sets": [{"group_id": 31, "name": "First"}]}]}'
    )
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    monkeypatch.setenv("TABLE_NAME", table.name)
    monkeypatch.setenv("TRACKED_SETS_PATH", str(config))
    monkeypatch.setattr(handler, "TcgCsvClient", FakeClient)
    assert handler.lambda_handler({}, None) == {"status": "saved", "cards": 1}
    assert handler.lambda_handler(event, None)["status"] == status
