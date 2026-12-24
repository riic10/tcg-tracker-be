"""Turns TCGCSV data into rows for the DynamoDB table.

Fields with no value are left out instead of being stored as null or zero.
"""

from collections import defaultdict
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal
from typing import Any

from tcg_shared.keys import card_key, card_meta_key, game_key, price_key, set_key

type Row = dict[str, Any]
type Prices = dict[str, dict[str, Decimal]]  # {"Normal": {"market": 0.10, "low": 0.01}}

# Pokemon packs include slips with an online code. TCGCSV gives them this rarity.
CODE_CARD = "Code Card"


def is_card(product: dict[str, Any]) -> bool:
    """True for playable cards; false for sealed products and online code slips."""
    fields = _extended_data(product)
    return ("Number" in fields or "Rarity" in fields) and fields.get("Rarity") != CODE_CARD


def group_prices(prices: list[dict[str, Any]]) -> dict[int, Prices]:
    """Collect a set's prices by product ID, then by version (Normal, Foil, ...).

    A missing price is left out, so charts show a gap instead of a fall to zero.
    """
    grouped: defaultdict[int, Prices] = defaultdict(dict)
    for entry in prices:
        values = _without_none({"market": entry["marketPrice"], "low": entry["lowPrice"]})
        if values:
            grouped[entry["productId"]][entry["subTypeName"]] = values
    return dict(grouped)


def price_changes(old: Prices, new: Prices) -> dict[str, Decimal]:
    """Percent change in market price for each version, such as {"Normal": 25.0}.

    A version is left out unless it has a market price on both days.
    """
    changes = {}
    for version, values in new.items():
        before, after = old.get(version, {}).get("market"), values.get("market")
        if before and after is not None:  # a zero "before" has no percent change
            percent = (after - before) / before * 100
            changes[version] = percent.quantize(Decimal("0.1"), ROUND_HALF_UP) + 0  # no "-0.0"
    return changes


def game_row(category_id: int, name: str) -> Row:
    """The row that puts a game in the games list."""
    return _row(game_key(category_id), {"categoryId": category_id, "name": name})


def set_row(group: dict[str, Any]) -> Row:
    """The row that puts a set in its game's list of sets."""
    category_id, group_id = group["categoryId"], group["groupId"]
    return _row(
        set_key(category_id, group_id),
        {
            "groupId": group_id,
            "categoryId": category_id,
            "name": group["name"],
            "abbreviation": group.get("abbreviation"),
            "releaseDate": datetime.fromisoformat(group["publishedOn"]).date().isoformat(),
        },
    )


def card_rows(
    product: dict[str, Any], prices: Prices, day: date, change_7d: dict[str, Decimal]
) -> list[Row]:
    """A card's three rows: in its set, its own details, and the day's price.

    Returns no rows if the card has no prices that day.
    """
    if not prices:
        return []
    product_id, group_id = product["productId"], product["groupId"]
    fields = _extended_data(product)
    details = {
        "productId": product_id,
        "groupId": group_id,
        "categoryId": product["categoryId"],
        "name": product["name"],
        "number": fields.get("Number"),
        "rarity": fields.get("Rarity"),
        "imageUrl": product.get("imageUrl"),
        "productUrl": product.get("url"),
        "prices": prices,
        "priceDate": day.isoformat(),
        "change7d": change_7d or None,
    }
    return [
        _row(card_key(group_id, product_id), details),
        _row(card_meta_key(product_id), details),
        price_row(product_id, prices, day),
    ]


def price_row(product_id: int, prices: Prices, day: date) -> Row:
    """A card's prices for one day, used to draw its chart."""
    return _row(price_key(product_id, day), {"prices": prices})


def _extended_data(product: dict[str, Any]) -> dict[str, str]:
    """Flatten TCGCSV's list of extra fields. It writes a missing value as the text "None"."""
    return {
        field["name"]: field["value"]
        for field in product["extendedData"]
        if field["value"] and field["value"] != "None"
    }


def _row(key: tuple[str, str], attributes: dict[str, Any]) -> Row:
    pk, sk = key
    return {"pk": pk, "sk": sk, **_without_none(attributes)}


def _without_none(values: dict[str, Any]) -> dict[str, Any]:
    return {name: value for name, value in values.items() if value is not None}
