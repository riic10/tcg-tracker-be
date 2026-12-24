import json
import logging
import os
import re
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from functools import cache
from typing import Any

import boto3

from tcg_api.store import Row, get_card, list_cards, list_games, list_prices, list_sets

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

type Event = dict[str, Any]

RANGE_DAYS = {"2w": 14, "3m": 90, "1y": 365, "all": None}
CACHE_SECONDS = 3600  # prices change once a day


class RequestError(Exception):
    """A problem with the request. The visitor sees the message."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


def lambda_handler(event: Event, context: Any) -> dict[str, Any]:
    """Entry point for AWS."""
    return respond(event, _table, datetime.now(UTC).date())


def respond(event: Event, get_table: Callable[[], Any], today: date) -> dict[str, Any]:
    """Answer one request. Never raises, so the visitor always gets a JSON reply."""
    try:
        route = ROUTES.get(event["routeKey"])
        if route is None:
            raise RequestError(404, "Not found")
        return _reply(200, route(get_table(), event, today))
    except RequestError as error:
        return _reply(error.status, {"error": str(error)})
    except Exception:
        logger.exception("Request failed: %s", event.get("rawPath"))
        return _reply(500, {"error": "Something went wrong"})


def games(table: Any, event: Event, today: date) -> list[Row]:
    return list_games(table)


def sets(table: Any, event: Event, today: date) -> list[Row]:
    found = list_sets(table, _read_id(event, "categoryId", "Game"))
    if not found:
        raise RequestError(404, "Game not found")
    return found


def cards(table: Any, event: Event, today: date) -> list[Row]:
    found = list_cards(table, _read_id(event, "groupId", "Set"))
    if not found:
        raise RequestError(404, "Set not found")
    return found


def card(table: Any, event: Event, today: date) -> Row:
    found = get_card(table, _read_id(event, "productId", "Card"))
    if found is None:
        raise RequestError(404, "Card not found")
    return found


def history(table: Any, event: Event, today: date) -> list[Row]:
    start = _start_day(event, today)
    prices = list_prices(table, _read_id(event, "productId", "Card"), start)
    if not prices:
        card(table, event, today)  # raises a 404 if the card doesn't exist
    return prices


ROUTES = {
    "GET /api/games": games,
    "GET /api/games/{categoryId}/sets": sets,
    "GET /api/sets/{groupId}/cards": cards,
    "GET /api/cards/{productId}": card,
    "GET /api/cards/{productId}/history": history,
}


def _read_id(event: Event, name: str, thing: str) -> int:
    """An ID from the web address. Anything but a normal whole number can't exist."""
    text = event["pathParameters"][name]
    if not re.fullmatch(r"[1-9][0-9]{0,9}", text):
        raise RequestError(404, f"{thing} not found")
    return int(text)


def _start_day(event: Event, today: date) -> date | None:
    """The first day of the requested range, or None for everything saved."""
    chosen = (event.get("queryStringParameters") or {}).get("range")
    if chosen not in RANGE_DAYS:
        raise RequestError(400, "range must be 2w, 3m, 1y or all")
    days = RANGE_DAYS[chosen]
    return None if days is None else today - timedelta(days=days)


def _reply(status: int, body: Any) -> dict[str, Any]:
    caching = f"public, max-age={CACHE_SECONDS}" if status == 200 else "no-store"
    return {
        "statusCode": status,
        "headers": {"Content-Type": "application/json", "Cache-Control": caching},
        "body": json.dumps(body, default=_to_number, separators=(",", ":")),
    }


def _to_number(value: Any) -> int | float:
    """DynamoDB returns every number as Decimal, which json can't write."""
    if not isinstance(value, Decimal):
        raise TypeError(f"Can't write {type(value).__name__} as JSON")
    return int(value) if value == value.to_integral_value() else float(value)


@cache
def _table() -> Any:
    """The table, connected once and reused by later requests."""
    return boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"])
