"""These tests use moto's in-memory imitation of AWS, never the real account."""

from datetime import date
from decimal import Decimal

import boto3
import pytest
from moto import mock_aws

from tcg_ingest.store import RETRY_DELAYS, read_prices, write_rows
from tcg_shared.keys import price_key

DAY = date(2026, 12, 16)
PRICES = {"Normal": {"market": Decimal("2.00"), "low": Decimal("1.50")}}


@pytest.fixture
def table():
    with mock_aws():
        yield boto3.resource("dynamodb", region_name="us-east-1").create_table(
            TableName="test",
            KeySchema=[
                {"AttributeName": "pk", "KeyType": "HASH"},
                {"AttributeName": "sk", "KeyType": "RANGE"},
            ],
            AttributeDefinitions=[
                {"AttributeName": "pk", "AttributeType": "S"},
                {"AttributeName": "sk", "AttributeType": "S"},
            ],
            BillingMode="PAY_PER_REQUEST",
        )


@pytest.fixture
def sleeps(monkeypatch):
    recorded = []
    monkeypatch.setattr("tcg_ingest.store.time.sleep", recorded.append)
    return recorded


def price_row(product_id, day=DAY, prices=PRICES):
    pk, sk = price_key(product_id, day)
    return {"pk": pk, "sk": sk, "prices": prices}


def test_writes_more_rows_than_fit_in_one_request(table):
    write_rows(table, [price_row(i) for i in range(1, 61)])
    assert table.scan()["Count"] == 60


def test_writing_the_same_day_twice_replaces_rows(table):
    newer = {"Normal": {"market": Decimal("3.00")}}
    write_rows(table, [price_row(1)])
    write_rows(table, [price_row(1, prices=newer)])
    assert table.scan()["Items"] == [price_row(1, prices=newer)]


def test_reads_prices_for_more_cards_than_fit_in_one_request(table):
    write_rows(table, [price_row(i) for i in range(1, 251)])
    assert read_prices(table, range(1, 251), DAY) == dict.fromkeys(range(1, 251), PRICES)


def test_reads_only_the_requested_day(table):
    write_rows(table, [price_row(1), price_row(2, day=date(2026, 12, 15))])
    assert read_prices(table, [1, 2, 3], DAY) == {1: PRICES}


def test_reading_no_cards_returns_nothing(table):
    assert read_prices(table, [], DAY) == {}


def test_asks_again_for_skipped_keys(table, sleeps, monkeypatch):
    write_rows(table, [price_row(1), price_row(2)])
    client = table.meta.client
    real = client.batch_get_item

    def skip_all_but_first(RequestItems):  # noqa: N803 (boto3's name)
        keys = RequestItems[table.name]["Keys"]
        response = real(RequestItems={table.name: {"Keys": keys[:1]}})
        response["UnprocessedKeys"] = {table.name: {"Keys": keys[1:]}} if keys[1:] else {}
        return response

    monkeypatch.setattr(client, "batch_get_item", skip_all_but_first)
    assert read_prices(table, [1, 2], DAY) == {1: PRICES, 2: PRICES}
    assert sleeps == [RETRY_DELAYS[0]]


def test_raises_if_keys_are_always_skipped(table, sleeps, monkeypatch):
    def skip_all(RequestItems):  # noqa: N803 (boto3's name)
        return {"Responses": {}, "UnprocessedKeys": RequestItems}

    monkeypatch.setattr(table.meta.client, "batch_get_item", skip_all)
    with pytest.raises(RuntimeError):
        read_prices(table, [1], DAY)
    assert sleeps == list(RETRY_DELAYS)
