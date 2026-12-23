from datetime import date, datetime

import pytest

from tcg_shared.keys import card_key, card_meta_key, game_key, ingest_status_key, price_key, set_key


def test_game_key():
    assert game_key(3) == ("GAMES", "GAME#3")


def test_set_key():
    assert set_key(3, 23821) == ("GAME#3", "SET#23821")


def test_card_key():
    assert card_key(23821, 610000) == ("SET#23821", "CARD#610000")


def test_card_meta_key():
    assert card_meta_key(610000) == ("CARD#610000", "META")


def test_card_meta_shares_partition_with_prices_but_not_sk_prefix():
    meta_pk, meta_sk = card_meta_key(610000)
    price_pk, _ = price_key(610000, date(2026, 12, 23))
    assert meta_pk == price_pk
    assert not meta_sk.startswith("PRICE#")


def test_price_key():
    assert price_key(610000, date(2026, 12, 23)) == ("CARD#610000", "PRICE#2026-12-23")


def test_ingest_status_key():
    assert ingest_status_key() == ("INGEST", "STATUS")


def test_price_keys_sort_in_date_order():
    days = [date(2026, 1, 2), date(2025, 12, 31), date(2026, 1, 10)]
    sks = sorted(price_key(1, d)[1] for d in days)
    assert sks == ["PRICE#2025-12-31", "PRICE#2026-01-02", "PRICE#2026-01-10"]


@pytest.mark.parametrize("bad", [None, 0, -5, "3", 3.0, True])
def test_rejects_bad_ids(bad):
    with pytest.raises(ValueError):
        card_key(bad, 1)
    with pytest.raises(ValueError):
        card_key(1, bad)
    with pytest.raises(ValueError):
        card_meta_key(bad)


@pytest.mark.parametrize("bad", ["2026-12-23", datetime(2026, 12, 23, 10, 0)])
def test_price_key_rejects_non_date(bad):
    with pytest.raises(ValueError):
        price_key(1, bad)
