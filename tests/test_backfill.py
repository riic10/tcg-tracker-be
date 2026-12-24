import io
import json
from datetime import date
from decimal import Decimal

import py7zr
import pytest
import requests

import backfill
from tcg_shared.config import TrackedGame, TrackedSet

DAY1, DAY2, DAY3 = date(2026, 12, 20), date(2026, 12, 21), date(2026, 12, 22)
GAMES = (TrackedGame(3, "Pokemon", (TrackedSet(31, "Old"), TrackedSet(32, "New"))),)


def prices_json(product_id):
    entries = [
        {"productId": i, "subTypeName": "Normal", "marketPrice": 0.1, "lowPrice": None}
        for i in (product_id, 1)
    ]
    return json.dumps({"success": True, "results": entries})


def archive(day):
    """A small archive laid out like TCGCSV's, including a set we don't track."""
    buffer = io.BytesIO()
    with py7zr.SevenZipFile(buffer, "w") as opened:
        for group_id in (31, 32, 99):
            opened.writestr(prices_json(group_id * 10), f"{day}/3/{group_id}/prices")
    return buffer.getvalue()


class FakeClient:
    """Set 31 is old; set 32 came out on DAY2. There is no archive for DAY3."""

    def __init__(self, error_status=404):
        self.error_status = error_status
        self.downloads = []

    def groups(self, category_id):
        return [
            {"groupId": 31, "publishedOn": "2020-01-01T00:00:00"},
            {"groupId": 32, "publishedOn": f"{DAY2}T00:00:00"},
        ]

    def products(self, category_id, group_id):
        return [
            {
                "productId": group_id * 10,
                "extendedData": [{"name": "Rarity", "value": "Common"}],
            },
            {"productId": 1, "extendedData": []},  # a booster box
        ]

    def price_archive(self, day):
        self.downloads.append(day)
        if day == DAY3:
            response = requests.Response()
            response.status_code = self.error_status
            raise requests.HTTPError(response=response)
        return archive(day)


def test_covers_exactly_one_year():
    days = list(backfill.days_between(backfill.FIRST_DAY, backfill.LAST_DAY))
    assert (days[0], days[-1], len(days)) == (date(2025, 12, 23), date(2026, 12, 22), 365)


def test_extracts_only_the_requested_sets():
    prices = backfill.extract_prices(archive(DAY1), DAY1, [(3, 31), (3, 12345)])
    assert prices == {"31": prices_json(310)}


def test_download_then_load(table, tmp_path):
    client = FakeClient()
    days = [DAY1, DAY2, DAY3]
    assert backfill.download(client, GAMES, days, tmp_path) == [DAY3]

    cards = backfill.card_ids(client, GAMES)
    assert cards == {310, 320}
    assert backfill.load(days, tmp_path, cards, table) == 3

    prices = {"Normal": {"market": Decimal("0.1")}}
    rows = sorted(table.scan()["Items"], key=lambda row: (row["pk"], row["sk"]))
    assert rows == [
        {"pk": "CARD#310", "sk": "PRICE#2026-12-20", "prices": prices},
        {"pk": "CARD#310", "sk": "PRICE#2026-12-21", "prices": prices},
        {"pk": "CARD#320", "sk": "PRICE#2026-12-21", "prices": prices},  # not before its release
    ]


def test_download_skips_days_it_already_has(tmp_path):
    backfill.download(FakeClient(), GAMES, [DAY1], tmp_path)
    again = FakeClient()
    backfill.download(again, GAMES, [DAY1, DAY2], tmp_path)
    assert again.downloads == [DAY2]


def test_download_stops_on_other_errors(tmp_path):
    with pytest.raises(requests.HTTPError):
        backfill.download(FakeClient(error_status=500), GAMES, [DAY3], tmp_path)


def test_load_without_write_saves_nothing(table, tmp_path, monkeypatch, capsys):
    backfill.download(FakeClient(), GAMES, [DAY2], tmp_path)
    monkeypatch.setattr(backfill, "FOLDER", tmp_path)
    monkeypatch.setattr(backfill, "TcgCsvClient", FakeClient)
    monkeypatch.setattr(backfill, "load_tracked_sets", lambda path: GAMES)
    monkeypatch.setattr(backfill, "find_table", lambda: table)
    monkeypatch.setattr("sys.argv", ["backfill.py", "load", "--start", str(DAY2)])
    backfill.main()
    assert "Would save 2 rows. Nothing saved." in capsys.readouterr().out
    assert table.scan()["Count"] == 0

    monkeypatch.setattr("sys.argv", ["backfill.py", "load", "--start", str(DAY2), "--write"])
    backfill.main()
    assert table.scan()["Count"] == 2
