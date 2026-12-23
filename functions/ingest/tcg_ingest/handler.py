import logging
import os
from collections.abc import Iterable
from datetime import UTC, date, timedelta
from typing import Any

import boto3

from tcg_ingest.store import read_last_update, read_prices, save_last_update, write_rows
from tcg_ingest.tcgcsv import TcgCsvClient
from tcg_ingest.transform import (
    card_rows,
    game_row,
    group_prices,
    is_card,
    price_changes,
    set_row,
)
from tcg_shared.config import TrackedGame, load_tracked_sets

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

CHANGE_PERIOD = timedelta(days=7)


class IngestError(Exception):
    """Some sets could not be saved. Raised at the end, after the others are done."""


def lambda_handler(event: dict[str, Any], context: Any) -> dict[str, Any]:
    """Entry point for AWS. Send {"force": true} to run even if TCGCSV hasn't updated."""
    return run(
        client=TcgCsvClient(),
        table=boto3.resource("dynamodb").Table(os.environ["TABLE_NAME"]),
        games=load_tracked_sets(os.environ["TRACKED_SETS_PATH"]),
        force=event.get("force") is True,
    )


def run(
    client: TcgCsvClient, table: Any, games: Iterable[TrackedGame], force: bool = False
) -> dict[str, Any]:
    """Save every tracked set, unless this TCGCSV update has already been saved."""
    updated = client.last_updated()
    if not force and read_last_update(table) == updated:
        logger.info("Already saved the update from %s", updated)
        return {"status": "skipped", "cards": 0}

    day = updated.astimezone(UTC).date()
    total = 0
    failed: list[str] = []
    for game in games:
        saved, failures = ingest_game(client, table, game, day)
        total += saved
        failed += failures

    if failed:
        raise IngestError(f"Saved {total} cards, but these failed: {', '.join(failed)}")
    save_last_update(table, updated)
    logger.info("Saved %d cards for %s", total, day)
    return {"status": "saved", "cards": total}


def ingest_game(
    client: TcgCsvClient, table: Any, game: TrackedGame, day: date
) -> tuple[int, list[str]]:
    """Save a game's tracked sets. Returns the cards saved and the names of failed sets."""
    try:
        groups = {group["groupId"]: group for group in client.groups(game.category_id)}
    except Exception:
        logger.exception("Could not list the sets for %s", game.name)
        return 0, [f"{game.name}: {tracked.name}" for tracked in game.sets]

    total = 0
    failed = []
    for tracked in game.sets:
        try:
            saved = ingest_set(client, table, groups[tracked.group_id], day)
        except Exception:
            logger.exception("Could not save %s: %s", game.name, tracked.name)
            failed.append(f"{game.name}: {tracked.name}")
        else:
            logger.info("%s: %s: %d cards", game.name, tracked.name, saved)
            total += saved
    if total:
        write_rows(table, [game_row(game.category_id, game.name)])
    return total, failed


def ingest_set(client: TcgCsvClient, table: Any, group: dict[str, Any], day: date) -> int:
    """Download, transform and save one set. Returns how many cards were saved."""
    category_id, group_id = group["categoryId"], group["groupId"]
    products = client.products(category_id, group_id)
    prices = group_prices(client.prices(category_id, group_id))

    cards = [p for p in products if is_card(p) and p["productId"] in prices]
    if not cards:
        return 0

    old_prices = read_prices(table, [c["productId"] for c in cards], day - CHANGE_PERIOD)
    rows = [set_row(group)]
    for card in cards:
        new = prices[card["productId"]]
        change = price_changes(old_prices.get(card["productId"], {}), new)
        rows += card_rows(card, new, day, change)
    write_rows(table, rows)
    return len(cards)
