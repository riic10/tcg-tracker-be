import argparse
import gzip
import json
import tempfile
from collections.abc import Iterable, Iterator
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

import boto3
import py7zr
import requests

from tcg_ingest.store import write_rows
from tcg_ingest.tcgcsv import TcgCsvClient
from tcg_ingest.transform import Row, group_prices, is_card, price_row
from tcg_shared.config import TrackedGame, load_tracked_sets

REPO = Path(__file__).parent.parent
FOLDER = REPO / ".backfill"
REGION = "us-east-1"

FIRST_DAY = date(2025, 12, 23)
LAST_DAY = date(2026, 12, 22)


def days_between(first: date, last: date) -> Iterator[date]:
    """Every day from first to last, including both."""
    for offset in range((last - first).days + 1):
        yield first + timedelta(days=offset)


def release_dates(
    client: TcgCsvClient, games: Iterable[TrackedGame]
) -> dict[tuple[int, int], date]:
    """When each tracked set came out, by (category_id, group_id)."""
    dates = {}
    for game in games:
        groups = {g["groupId"]: g for g in client.groups(game.category_id)}
        for tracked in game.sets:
            published = groups[tracked.group_id]["publishedOn"]
            dates[game.category_id, tracked.group_id] = datetime.fromisoformat(published).date()
    return dates


def extract_prices(archive: bytes, day: date, sets: Iterable[tuple[int, int]]) -> dict[str, str]:
    """Pull the given sets' price files out of a day's archive, as {group_id: JSON text}."""
    paths = {f"{day}/{category_id}/{group_id}/prices": group_id for category_id, group_id in sets}
    with tempfile.TemporaryDirectory() as folder:
        archive_path = Path(folder, "prices.7z")
        archive_path.write_bytes(archive)
        with py7zr.SevenZipFile(archive_path) as opened:
            present = [name for name in opened.getnames() if name in paths]
            if present:
                opened.extract(path=folder, targets=present)
        return {str(paths[name]): Path(folder, name).read_text("utf-8") for name in present}


def download(
    client: TcgCsvClient, games: Iterable[TrackedGame], days: Iterable[date], folder: Path
) -> list[date]:
    """Save our sets' prices for each day. Returns the days that have no archive."""
    released = release_dates(client, games)
    folder.mkdir(exist_ok=True)
    missing = []
    for day in days:
        saved = folder / f"{day}.json.gz"
        if saved.exists():
            continue
        try:
            archive = client.price_archive(day)
        except requests.HTTPError as error:
            if error.response.status_code != 404:
                raise
            print(f"{day}: no archive")
            missing.append(day)
            continue
        prices = extract_prices(archive, day, [key for key, out in released.items() if out <= day])
        partial = saved.with_suffix(".partial")
        partial.write_bytes(gzip.compress(json.dumps(prices).encode()))
        partial.rename(saved)
        print(f"{day}: {len(prices)} sets")
    return missing


def card_ids(client: TcgCsvClient, games: Iterable[TrackedGame]) -> set[int]:
    """IDs of every card in the tracked sets. Archives don't say which products are cards."""
    return {
        product["productId"]
        for game in games
        for tracked in game.sets
        for product in client.products(game.category_id, tracked.group_id)
        if is_card(product)
    }


def day_rows(saved: Path, cards: set[int]) -> list[Row]:
    """One downloaded day as price rows."""
    day = date.fromisoformat(saved.name.removesuffix(".json.gz"))
    rows = []
    for text in json.loads(gzip.decompress(saved.read_bytes())).values():
        prices = group_prices(json.loads(text, parse_float=Decimal)["results"])
        rows += [price_row(card, prices[card], day) for card in prices if card in cards]
    return rows


def load(days: Iterable[date], folder: Path, cards: set[int], table: Any | None) -> int:
    """Save the downloaded days and return the row count. Without a table, only count."""
    total = 0
    for day in days:
        saved = folder / f"{day}.json.gz"
        if not saved.exists():
            print(f"{day}: not downloaded, skipping")
            continue
        rows = day_rows(saved, cards)
        if table is not None:
            write_rows(table, rows)
        total += len(rows)
        print(f"{day}: {len(rows)} rows")
    return total


def find_table() -> Any:
    """The deployed table. Its name is an output of the TcgData stack."""
    stacks = boto3.client("cloudformation", region_name=REGION).describe_stacks(StackName="TcgData")
    outputs = {o["OutputKey"]: o["OutputValue"] for o in stacks["Stacks"][0]["Outputs"]}
    return boto3.resource("dynamodb", region_name=REGION).Table(outputs["TableName"])


def main() -> None:
    parser = argparse.ArgumentParser(description="Load a year of past prices.")
    parser.add_argument("step", choices=["download", "load"])
    parser.add_argument("--write", action="store_true", help="load: save to the real table")
    parser.add_argument(
        "--start", type=date.fromisoformat, default=FIRST_DAY, help="continue from this day"
    )
    args = parser.parse_args()
    if args.start < FIRST_DAY:
        parser.error(f"--start can't be before {FIRST_DAY}")

    client = TcgCsvClient()
    games = load_tracked_sets(REPO / "config" / "tracked_sets.json")
    days = days_between(args.start, LAST_DAY)

    if args.step == "download":
        missing = download(client, games, days, FOLDER)
        print(f"Done. Days with no archive: {len(missing)}")
        return
    table = find_table() if args.write else None
    total = load(days, FOLDER, card_ids(client, games), table)
    print(f"Saved {total:,} rows." if args.write else f"Would save {total:,} rows. Nothing saved.")


if __name__ == "__main__":
    main()
