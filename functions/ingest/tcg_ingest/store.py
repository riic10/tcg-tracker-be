"""Reads and writes the DynamoDB table. The only ingest module that talks to it."""

import time
from collections.abc import Iterable
from datetime import date, datetime
from itertools import batched
from typing import Any

from tcg_ingest.transform import Prices, Row
from tcg_shared.keys import ingest_status_key, price_key

MAX_KEYS_PER_READ = 100
RETRY_DELAYS = (0.1, 0.5, 2)


def write_rows(table: Any, rows: Iterable[Row]) -> None:
    """Save rows, replacing any that already have the same pk and sk.

    batch_writer sends 25 rows per request and resends any that DynamoDB skips.
    """
    with table.batch_writer() as batch:
        for row in rows:
            batch.put_item(Item=row)


def read_prices(table: Any, product_ids: Iterable[int], day: date) -> dict[int, Prices]:
    """Each card's saved prices for one day. Cards with none that day are left out."""
    found: dict[int, Prices] = {}
    for ids in batched(product_ids, MAX_KEYS_PER_READ, strict=False):
        id_by_pk: dict[str, int] = {}
        keys = []
        for product_id in ids:
            pk, sk = price_key(product_id, day)
            id_by_pk[pk] = product_id
            keys.append({"pk": pk, "sk": sk})
        for row in _batch_get(table, keys):
            found[id_by_pk[row["pk"]]] = row["prices"]
    return found


def read_last_update(table: Any) -> datetime | None:
    """The last TCGCSV update that was fully saved, or None before the first run."""
    pk, sk = ingest_status_key()
    row = table.get_item(Key={"pk": pk, "sk": sk}).get("Item")
    return datetime.fromisoformat(row["lastUpdate"]) if row else None


def save_last_update(table: Any, updated: datetime) -> None:
    """Record that a TCGCSV update has been fully saved."""
    pk, sk = ingest_status_key()
    table.put_item(Item={"pk": pk, "sk": sk, "lastUpdate": updated.isoformat()})


def _batch_get(table: Any, keys: list[dict[str, str]]) -> list[Row]:
    """Fetch rows by key. When busy, DynamoDB skips some keys, so ask again for those."""
    client = table.meta.client
    rows: list[Row] = []
    request = {table.name: {"Keys": keys}}
    for delay in (*RETRY_DELAYS, None):
        response = client.batch_get_item(RequestItems=request)
        rows += response["Responses"].get(table.name, [])
        request = response.get("UnprocessedKeys")
        if not request:
            return rows
        if delay is not None:
            time.sleep(delay)
    raise RuntimeError("DynamoDB kept skipping keys; it may be overloaded")
