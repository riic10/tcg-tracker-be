"""These tests use moto's in-memory imitation of AWS, never the real account."""

import json
from datetime import date, timedelta
from decimal import Decimal

import pytest

from tcg_api import handler
from tcg_api.handler import respond
from tcg_ingest.store import write_rows
from tcg_ingest.transform import card_rows, game_row, price_row, set_row

TODAY = date(2026, 12, 23)
PRICES = {"Normal": {"market": Decimal("2.50"), "low": Decimal("1")}}
JSON_PRICES = {"Normal": {"market": 2.5, "low": 1}}

GAME = {"categoryId": 3, "name": "Pokemon"}
SET = {
    "groupId": 23821,
    "categoryId": 3,
    "name": "Prismatic Evolutions",
    "abbreviation": "PRE",
    "releaseDate": "2025-01-17",
}
CARD = {
    "productId": 610356,
    "groupId": 23821,
    "categoryId": 3,
    "name": "Exeggcute",
    "number": "001/131",
    "prices": JSON_PRICES,
    "priceDate": "2026-12-23",
    "change7d": {"Normal": -12.5},
}


@pytest.fixture
def ask(table):
    """Send a request the way API Gateway does. Returns the status, body and headers."""
    group = {**SET, "publishedOn": "2025-01-17T00:00:00"}
    product = {**CARD, "extendedData": [{"name": "Number", "value": "001/131"}]}
    change = {"Normal": Decimal("-12.5")}
    rows = [game_row(3, "Pokemon"), set_row(group), *card_rows(product, PRICES, TODAY, change)]
    write_rows(table, rows)

    def send(route, query=None, **ids):
        event = {"routeKey": f"GET /api{route}", "rawPath": "/api/test"}
        if ids:
            event["pathParameters"] = ids
        if query:
            event["queryStringParameters"] = query
        reply = respond(event, lambda: table, TODAY)
        return reply["statusCode"], json.loads(reply["body"]), reply["headers"]

    return send


@pytest.mark.parametrize(
    ("route", "ids", "expected"),
    [
        ("/games", {}, [GAME]),
        ("/games/{categoryId}/sets", {"categoryId": "3"}, [SET]),
        ("/sets/{groupId}/cards", {"groupId": "23821"}, [CARD]),
        ("/cards/{productId}", {"productId": "610356"}, CARD),
    ],
)
def test_answers_each_question(ask, route, ids, expected):
    status, body, headers = ask(route, **ids)
    assert (status, body) == (200, expected)
    assert headers == {
        "Content-Type": "application/json",
        "Cache-Control": "public, max-age=3600",
    }


@pytest.mark.parametrize(
    ("chosen", "days_ago"),
    [("2w", [14, 0]), ("3m", [90, 15, 14, 0]), ("1y", [365, 91, 90, 15, 14, 0])],
)
def test_history_covers_the_chosen_range(ask, table, chosen, days_ago):
    save_history(table)
    status, body, _ = ask("/cards/{productId}/history", {"range": chosen}, productId="610356")
    assert status == 200
    assert body == [
        {"date": str(TODAY - timedelta(days=days)), "prices": JSON_PRICES} for days in days_ago
    ]


def test_history_can_return_everything(ask, table):
    save_history(table)
    _, body, _ = ask("/cards/{productId}/history", {"range": "all"}, productId="610356")
    assert len(body) == 7


def save_history(table):
    days = [TODAY - timedelta(days=days) for days in (14, 15, 90, 91, 365, 366)]
    write_rows(table, [price_row(610356, PRICES, day) for day in days])


def test_history_is_empty_for_a_card_with_no_prices_in_the_range(ask, table):
    table.delete_item(Key={"pk": "CARD#610356", "sk": "PRICE#2026-12-23"})
    status, body, _ = ask("/cards/{productId}/history", {"range": "2w"}, productId="610356")
    assert (status, body) == (200, [])


@pytest.mark.parametrize("query", [None, {"range": ""}, {"range": "5y"}, {"other": "2w"}])
def test_history_needs_a_known_range(ask, query):
    status, body, headers = ask("/cards/{productId}/history", query, productId="610356")
    assert (status, body) == (400, {"error": "range must be 2w, 3m, 1y or all"})
    assert headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("bad_id", ["1", "abc", "0", "-3", "3.0", " 3", "٣", "", "9" * 5000])
@pytest.mark.parametrize(
    ("route", "name", "thing"),
    [
        ("/games/{categoryId}/sets", "categoryId", "Game"),
        ("/sets/{groupId}/cards", "groupId", "Set"),
        ("/cards/{productId}", "productId", "Card"),
        ("/cards/{productId}/history", "productId", "Card"),
    ],
)
def test_unknown_ids_are_not_found(ask, route, name, thing, bad_id):
    status, body, headers = ask(route, {"range": "2w"}, **{name: bad_id})
    assert (status, body) == (404, {"error": f"{thing} not found"})
    assert headers["Cache-Control"] == "no-store"


def test_unknown_route_is_not_found(ask):
    assert ask("/secrets")[:2] == (404, {"error": "Not found"})


def test_unexpected_errors_are_logged_but_not_shown(caplog):
    def broken_table():
        raise RuntimeError("private details")

    reply = respond({"routeKey": "GET /api/games", "rawPath": "/api/games"}, broken_table, TODAY)
    assert reply["statusCode"] == 500
    assert json.loads(reply["body"]) == {"error": "Something went wrong"}
    assert reply["headers"]["Cache-Control"] == "no-store"
    assert "private details" in caplog.text


def test_lambda_handler_reads_the_configured_table(ask, table, monkeypatch):
    monkeypatch.setenv("TABLE_NAME", table.name)
    monkeypatch.setenv("AWS_DEFAULT_REGION", "us-east-1")
    handler._table.cache_clear()
    reply = handler.lambda_handler({"routeKey": "GET /api/games"}, None)
    handler._table.cache_clear()
    assert json.loads(reply["body"]) == [GAME]
