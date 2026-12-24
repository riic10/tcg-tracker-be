import time
from datetime import date, datetime
from decimal import Decimal
from typing import Any

import requests

BASE_URL = "https://tcgcsv.com"
USER_AGENT = "tcg-tracker/0.1"
REQUEST_DELAY = 0.25  # seconds between requests
ARCHIVE_DELAY = 5  # TCGCSV allows one archive request every 5 seconds
TIMEOUT = 20  # seconds
RETRY_DELAYS = (1, 2, 4)  # seconds to wait before each retry

TEMPORARY_STATUSES = {429, 500, 502, 503, 504}
TEMPORARY_ERRORS = (
    requests.ConnectionError,
    requests.Timeout,
    requests.exceptions.ChunkedEncodingError,  # connection dropped mid-download
)


class TcgCsvClient:
    """Downloads data from TCGCSV. A failed download raises; it never returns an empty list."""

    def __init__(self) -> None:
        self._session = requests.Session()
        self._session.headers["User-Agent"] = USER_AGENT
        self._has_sent_request = False

    def last_updated(self) -> datetime:
        """When TCGCSV last refreshed its data."""
        updated = datetime.fromisoformat(self._get("/last-updated.txt").text.strip())
        if updated.tzinfo is None:
            raise ValueError(f"last-updated.txt has no timezone: {updated}")
        return updated

    def groups(self, category_id: int) -> list[dict[str, Any]]:
        """Every set in a game. TCGCSV calls a set a "group"."""
        return self._get_results(f"/tcgplayer/{category_id}/groups")

    def products(self, category_id: int, group_id: int) -> list[dict[str, Any]]:
        """Everything sold in a set, including sealed boxes and packs."""
        return self._get_results(f"/tcgplayer/{category_id}/{group_id}/products")

    def prices(self, category_id: int, group_id: int) -> list[dict[str, Any]]:
        """Current prices for a set: one entry per product and version (Normal, Foil, ...)."""
        return self._get_results(f"/tcgplayer/{category_id}/{group_id}/prices")

    def price_archive(self, day: date) -> bytes:
        """Every game's prices for a past day, as a .7z file. Used only by the backfill."""
        path = f"/archive/tcgplayer/prices-{day}.ppmd.7z"
        return self._get(path, delay=ARCHIVE_DELAY).content

    def _get_results(self, path: str) -> list[dict[str, Any]]:
        body = self._get(path).json(parse_float=Decimal)
        if not isinstance(body, dict) or body.get("success") is not True:
            raise ValueError(f"TCGCSV reported a failure for {path}")
        results = body.get("results")
        if not isinstance(results, list):
            raise ValueError(f"TCGCSV sent no results list for {path}")
        return results

    def _get(self, path: str, delay: float = REQUEST_DELAY) -> requests.Response:
        """Download a path, retrying temporary problems. Other errors raise straight away."""
        for retry_delay in RETRY_DELAYS:
            try:
                response = self._send(path, delay)
            except TEMPORARY_ERRORS:
                pass
            else:
                if response.status_code not in TEMPORARY_STATUSES:
                    response.raise_for_status()
                    return response
            time.sleep(retry_delay)

        response = self._send(path, delay)
        response.raise_for_status()
        return response

    def _send(self, path: str, delay: float) -> requests.Response:
        if self._has_sent_request:
            time.sleep(delay)
        self._has_sent_request = True
        return self._session.get(BASE_URL + path, timeout=TIMEOUT)
