"""Reads the DynamoDB table for the API. Nothing here writes to it."""

from datetime import date
from typing import Any

from boto3.dynamodb.conditions import ConditionBase, Key

from tcg_shared.keys import (
    GAMES_PK,
    PRICE_SK_PREFIX,
    card_meta_key,
    card_pk,
    game_pk,
    price_key,
    set_pk,
)

type Row = dict[str, Any]


def list_games(table: Any) -> list[Row]:
    """Every tracked game."""
    return [_public(row) for row in _query(table, Key("pk").eq(GAMES_PK))]


def list_sets(table: Any, category_id: int) -> list[Row]:
    """A game's sets. Empty if the game doesn't exist."""
    return [_public(row) for row in _query(table, Key("pk").eq(game_pk(category_id)))]


def list_cards(table: Any, group_id: int) -> list[Row]:
    """A set's cards with their latest prices. Empty if the set doesn't exist."""
    return [_public(row) for row in _query(table, Key("pk").eq(set_pk(group_id)))]


def get_card(table: Any, product_id: int) -> Row | None:
    """One card with its latest prices, or None if it doesn't exist."""
    pk, sk = card_meta_key(product_id)
    row = table.get_item(Key={"pk": pk, "sk": sk}).get("Item")
    return _public(row) if row else None


def list_prices(table: Any, product_id: int, start: date | None) -> list[Row]:
    """A card's daily prices from start onwards, oldest first. None means everything saved."""
    if start is None:
        days = Key("sk").begins_with(PRICE_SK_PREFIX)
    else:
        _, first_sk = price_key(product_id, start)
        # "~" sorts after every digit, so this stops at the last price row.
        days = Key("sk").between(first_sk, f"{PRICE_SK_PREFIX}~")
    rows = _query(table, Key("pk").eq(card_pk(product_id)) & days)
    return [
        {"date": row["sk"].removeprefix(PRICE_SK_PREFIX), "prices": row["prices"]} for row in rows
    ]


def _query(table: Any, condition: ConditionBase) -> list[Row]:
    """Every matching row, in sk order. DynamoDB sends at most 1 MB at a time."""
    response = table.query(KeyConditionExpression=condition)
    rows = response["Items"]
    while "LastEvaluatedKey" in response:
        response = table.query(
            KeyConditionExpression=condition, ExclusiveStartKey=response["LastEvaluatedKey"]
        )
        rows += response["Items"]
    return rows


def _public(row: Row) -> Row:
    """The row without the table's own keys."""
    return {name: value for name, value in row.items() if name not in ("pk", "sk")}
