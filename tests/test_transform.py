from datetime import date
from decimal import Decimal

import pytest

from tcg_ingest.transform import (
    card_rows,
    game_row,
    group_prices,
    is_card,
    price_changes,
    set_row,
)

DAY = date(2026, 12, 23)
PRICES = {"Normal": {"market": Decimal("0.10"), "low": Decimal("0.01")}}


def product(**extended):
    """A product shaped like TCGCSV's. Keyword arguments become its extra fields."""
    return {
        "productId": 610356,
        "name": "Exeggcute",
        "imageUrl": "https://img.example/610356.jpg",
        "categoryId": 3,
        "groupId": 23821,
        "url": "https://shop.example/610356",
        "extendedData": [{"name": k, "displayName": k, "value": v} for k, v in extended.items()],
    }


def price(product_id=610356, version="Normal", market="0.10", low="0.01"):
    return {
        "productId": product_id,
        "subTypeName": version,
        "marketPrice": market and Decimal(market),
        "lowPrice": low and Decimal(low),
        "midPrice": Decimal("0.15"),
    }


@pytest.mark.parametrize(
    ("fields", "expected"),
    [
        ({"Number": "001/131", "Rarity": "Common"}, True),
        ({"Rarity": "Common"}, True),
        ({"Number": "001/131"}, True),
        ({"Number": "001/131", "Rarity": "None"}, True),
        ({"Rarity": "Code Card"}, False),
        ({"Description": "A booster box"}, False),
        ({}, False),
    ],
)
def test_is_card(fields, expected):
    assert is_card(product(**fields)) is expected


def test_group_prices_by_card_and_version():
    grouped = group_prices([price(1), price(1, "Holofoil", "2.50", "2.00"), price(2)])
    assert grouped == {
        1: {
            "Normal": {"market": Decimal("0.10"), "low": Decimal("0.01")},
            "Holofoil": {"market": Decimal("2.50"), "low": Decimal("2.00")},
        },
        2: {"Normal": {"market": Decimal("0.10"), "low": Decimal("0.01")}},
    }


def test_group_prices_leaves_out_missing_values():
    prices = [price(1, market=None), price(1, "Foil", None, None), price(2, market=None, low=None)]
    assert group_prices(prices) == {1: {"Normal": {"low": Decimal("0.01")}}}


def test_group_prices_keeps_a_real_zero():
    assert group_prices([price(1, low="0")])[1]["Normal"]["low"] == 0


def market(value):
    return {"Normal": {"market": Decimal(value)}}


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("2.00", "2.50", "25.0"),
        ("2.00", "1.00", "-50.0"),
        ("3.00", "4.00", "33.3"),
        ("2.00", "2.00", "0.0"),
        ("2.00", "0", "-100.0"),
    ],
)
def test_price_changes(old, new, expected):
    assert price_changes(market(old), market(new)) == {"Normal": Decimal(expected)}


def test_tiny_drop_is_not_negative_zero():
    assert str(price_changes(market("10000"), market("9999.99"))["Normal"]) == "0.0"


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ({}, market("1.00")),
        (market("1.00"), {}),
        (market("0"), market("1.00")),
        ({"Foil": {"market": Decimal("1.00")}}, market("1.00")),
        ({"Normal": {"low": Decimal("1.00")}}, market("1.00")),
        (market("1.00"), {"Normal": {"low": Decimal("1.00")}}),
    ],
)
def test_price_changes_needs_a_market_price_on_both_days(old, new):
    assert price_changes(old, new) == {}


def test_game_row():
    assert game_row(3, "Pokemon") == {
        "pk": "GAMES",
        "sk": "GAME#3",
        "categoryId": 3,
        "name": "Pokemon",
    }


def test_set_row():
    group = {
        "groupId": 23821,
        "categoryId": 3,
        "name": "SV: Prismatic Evolutions",
        "abbreviation": "PRE",
        "publishedOn": "2025-01-17T00:00:00",
    }
    assert set_row(group) == {
        "pk": "GAME#3",
        "sk": "SET#23821",
        "groupId": 23821,
        "categoryId": 3,
        "name": "SV: Prismatic Evolutions",
        "abbreviation": "PRE",
        "releaseDate": "2025-01-17",
    }


def test_card_rows():
    details = {
        "productId": 610356,
        "groupId": 23821,
        "categoryId": 3,
        "name": "Exeggcute",
        "number": "001/131",
        "rarity": "Common",
        "imageUrl": "https://img.example/610356.jpg",
        "productUrl": "https://shop.example/610356",
        "prices": PRICES,
        "priceDate": "2026-12-23",
        "change7d": {"Normal": Decimal("25.0")},
    }
    assert card_rows(
        product(Number="001/131", Rarity="Common"), PRICES, DAY, {"Normal": Decimal("25.0")}
    ) == [
        {"pk": "SET#23821", "sk": "CARD#610356", **details},
        {"pk": "CARD#610356", "sk": "META", **details},
        {"pk": "CARD#610356", "sk": "PRICE#2026-12-23", "prices": PRICES},
    ]


def test_card_rows_leaves_out_missing_details():
    row = card_rows(product(Rarity="None"), PRICES, DAY, {})[0]
    assert "number" not in row
    assert "rarity" not in row
    assert "change7d" not in row


def test_card_without_prices_has_no_rows():
    assert card_rows(product(Rarity="Common"), {}, DAY, {}) == []
