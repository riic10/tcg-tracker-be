"""These tests use fake responses. The `responses` library blocks real requests."""

from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
import requests
import responses

from tcg_ingest.tcgcsv import (
    ARCHIVE_DELAY,
    BASE_URL,
    REQUEST_DELAY,
    RETRY_DELAYS,
    TIMEOUT,
    TcgCsvClient,
)

GROUPS_URL = f"{BASE_URL}/tcgplayer/3/groups"
PRICES_URL = f"{BASE_URL}/tcgplayer/3/23821/prices"


@pytest.fixture(autouse=True)
def web():
    with responses.RequestsMock() as mock:
        yield mock


@pytest.fixture(autouse=True)
def sleeps(monkeypatch):
    """Record sleeps instead of waiting."""
    recorded = []
    monkeypatch.setattr("tcg_ingest.tcgcsv.time.sleep", recorded.append)
    return recorded


def ok(results):
    return {"success": True, "errors": [], "results": results}


def test_last_updated(web):
    web.get(f"{BASE_URL}/last-updated.txt", body="2026-12-23T20:06:05+0000\n")
    assert TcgCsvClient().last_updated() == datetime(2026, 12, 23, 20, 6, 5, tzinfo=UTC)


def test_last_updated_requires_a_timezone(web):
    web.get(f"{BASE_URL}/last-updated.txt", body="2026-12-23T20:06:05")
    with pytest.raises(ValueError, match="no timezone"):
        TcgCsvClient().last_updated()


def test_groups_products_and_prices_use_the_right_urls(web):
    web.get(GROUPS_URL, json=ok([{"groupId": 23821}]))
    web.get(f"{BASE_URL}/tcgplayer/3/23821/products", json=ok([{"productId": 1}]))
    web.get(PRICES_URL, json=ok([{"productId": 1, "marketPrice": 5}]))
    client = TcgCsvClient()
    assert client.groups(3) == [{"groupId": 23821}]
    assert client.products(3, 23821) == [{"productId": 1}]
    assert client.prices(3, 23821) == [{"productId": 1, "marketPrice": 5}]


def test_price_archive(web):
    web.get(f"{BASE_URL}/archive/tcgplayer/prices-2026-12-22.ppmd.7z", body=b"7z data")
    assert TcgCsvClient().price_archive(date(2026, 12, 22)) == b"7z data"


def test_waits_longer_between_archives_even_when_retrying(web, sleeps):
    url = f"{BASE_URL}/archive/tcgplayer/prices-2026-12-22.ppmd.7z"
    web.get(url, status=429)
    web.get(url, body=b"7z data")
    client = TcgCsvClient()
    client.price_archive(date(2026, 12, 22))
    client.price_archive(date(2026, 12, 22))
    assert sleeps == [RETRY_DELAYS[0], ARCHIVE_DELAY, ARCHIVE_DELAY]


def test_prices_are_exact_decimals(web):
    web.get(PRICES_URL, body='{"success": true, "results": [{"marketPrice": 0.1}]}')
    price = TcgCsvClient().prices(3, 23821)[0]["marketPrice"]
    assert isinstance(price, Decimal)
    assert price == Decimal("0.1")


def test_identifies_itself_and_sets_a_timeout(web):
    web.get(GROUPS_URL, json=ok([]))
    TcgCsvClient().groups(3)
    request = web.calls[0].request
    assert request.headers["User-Agent"] == "tcg-tracker/0.1"
    assert request.req_kwargs["timeout"] == TIMEOUT


def test_pauses_between_requests_but_not_before_the_first(web, sleeps):
    web.get(GROUPS_URL, json=ok([]))
    client = TcgCsvClient()
    client.groups(3)
    assert sleeps == []
    client.groups(3)
    assert sleeps == [REQUEST_DELAY]


@pytest.mark.parametrize(
    "problem",
    [
        {"status": 503},
        {"status": 429},
        {"body": requests.ConnectionError()},
        {"body": requests.Timeout()},
        {"body": requests.exceptions.ChunkedEncodingError()},
    ],
)
def test_retries_temporary_problems(web, sleeps, problem):
    web.get(GROUPS_URL, **problem)
    web.get(GROUPS_URL, json=ok([{"groupId": 1}]))
    assert TcgCsvClient().groups(3) == [{"groupId": 1}]
    assert sleeps == [RETRY_DELAYS[0], REQUEST_DELAY]


@pytest.mark.parametrize(
    ("problem", "error"),
    [
        ({"status": 503}, requests.HTTPError),
        ({"body": requests.ConnectionError()}, requests.ConnectionError),
    ],
)
def test_raises_when_every_retry_fails(web, problem, error):
    web.get(GROUPS_URL, **problem)
    with pytest.raises(error):
        TcgCsvClient().groups(3)
    assert len(web.calls) == 1 + len(RETRY_DELAYS)


def test_does_not_retry_not_found(web):
    web.get(GROUPS_URL, status=404)
    with pytest.raises(requests.HTTPError):
        TcgCsvClient().groups(3)
    assert len(web.calls) == 1


@pytest.mark.parametrize(
    "body",
    ['{"success": false, "results": []}', '{"success": true}', "[]", "<html>oops</html>"],
)
def test_rejects_unexpected_responses(web, body):
    web.get(GROUPS_URL, body=body)
    with pytest.raises(ValueError):
        TcgCsvClient().groups(3)
