"""These tests use moto's in-memory imitation of AWS, never the real account."""

from datetime import date
from decimal import Decimal

import pytest

from tcg_api.store import get_card, list_cards, list_games, list_prices, list_sets
from tcg_ingest.store import write_rows
from tcg_ingest.transform import card_rows, game_row, price_row, set_row

DAY = date(2026, 12, 23)
PRICES = {"Normal": {"market": Decimal("2.50"), "low": Decimal("1.50")}}


def product(product_id, group_id=23821, name="Pikachu"):
    return {
        "productId": product_id,
        "groupId": group_id,
        "categoryId": 3,
        "name": name,
        "imageUrl": "https://example.com/card.jpg",
        "url": "https://example.com/card",
        "extendedData": [{"name": "Number", "value": "001/131"}],
    }


def card(product_id, **changes):
    return card_rows(product(product_id, **changes), PRICES, DAY, {"Normal": Decimal("25.0")})


def group(group_id, category_id=3):
    return {
        "groupId": group_id,
        "categoryId": category_id,
        "name": f"Set {group_id}",
        "abbreviation": "ABC",
        "publishedOn": "2025-01-17T00:00:00",
    }


def test_lists_games_without_table_keys(table):
    write_rows(table, [game_row(3, "Pokemon"), game_row(89, "Riftbound")])
    games = sorted(list_games(table), key=lambda game: game["categoryId"])
    assert games == [
        {"categoryId": 3, "name": "Pokemon"},
        {"categoryId": 89, "name": "Riftbound"},
    ]


def test_lists_only_the_given_games_sets(table):
    write_rows(table, [game_row(3, "Pokemon"), set_row(group(23821)), set_row(group(24344, 89))])
    assert list_sets(table, 3) == [
        {
            "groupId": 23821,
            "categoryId": 3,
            "name": "Set 23821",
            "abbreviation": "ABC",
            "releaseDate": "2025-01-17",
        }
    ]


def test_lists_only_the_given_sets_cards(table):
    write_rows(table, [*card(1), *card(2), *card(3, group_id=24587)])
    assert [row["productId"] for row in list_cards(table, 23821)] == [1, 2]


def test_gets_one_card(table):
    write_rows(table, [*card(1), *card(2)])
    assert get_card(table, 1) == {
        "productId": 1,
        "groupId": 23821,
        "categoryId": 3,
        "name": "Pikachu",
        "number": "001/131",
        "imageUrl": "https://example.com/card.jpg",
        "productUrl": "https://example.com/card",
        "prices": PRICES,
        "priceDate": "2026-12-23",
        "change7d": {"Normal": Decimal("25.0")},
    }
    assert list_cards(table, 23821)[0] == get_card(table, 1)


def test_unknown_ids_return_nothing(table):
    assert list_games(table) == []
    assert list_sets(table, 3) == []
    assert list_cards(table, 23821) == []
    assert get_card(table, 1) is None
    assert list_prices(table, 1, None) == []


@pytest.mark.parametrize(
    ("start", "expected"),
    [
        (None, ["2025-12-31", "2026-12-21", "2026-12-22", "2026-12-23"]),
        (date(2026, 12, 22), ["2026-12-22", "2026-12-23"]),
        (date(2026, 12, 24), []),
    ],
)
def test_lists_prices_from_the_start_day_oldest_first(table, start, expected):
    days = [date(2026, 12, 22), date(2025, 12, 31), date(2026, 12, 21)]
    write_rows(table, [*card(1), *card(2), *(price_row(1, PRICES, day) for day in days)])
    prices = list_prices(table, 1, start)
    assert [day["date"] for day in prices] == expected
    assert all(day == {"date": day["date"], "prices": PRICES} for day in prices)


def test_lists_a_set_too_big_for_one_reply(table):
    long_name = "x" * 10_000
    write_rows(table, [row for i in range(1, 251) for row in card(i, name=long_name)])
    first_reply = table.query(
        KeyConditionExpression="pk = :pk", ExpressionAttributeValues={":pk": "SET#23821"}
    )
    assert "LastEvaluatedKey" in first_reply
    assert len(list_cards(table, 23821)) == 250
