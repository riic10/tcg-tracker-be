"""DynamoDB key builders for the single `tcg` table.

Every pk/sk string is built here so the ingest and API Lambdas can never disagree
on the format. Each function returns a ``(pk, sk)`` tuple.

    Item          pk                  sk
    ----------    ----------------    ----------------------
    Game          GAMES               GAME#{category_id}
    Set           GAME#{category_id}  SET#{group_id}
    Card latest   SET#{group_id}      CARD#{product_id}
    Card details  CARD#{product_id}   META
    Daily price   CARD#{product_id}   PRICE#{YYYY-MM-DD}
    Ingest status INGEST              STATUS
"""

from datetime import date, datetime

GAMES_PK = "GAMES"
CARD_META_SK = "META"
PRICE_SK_PREFIX = "PRICE#"
INGEST_STATUS_KEY = ("INGEST", "STATUS")


def require_id(name: str, value: int) -> int:
    """Reject non-integers (including bools) and non-positive IDs.

    Without this, a missing ID would silently produce keys like ``CARD#None``.
    """
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise ValueError(f"{name} must be a positive int, got {value!r}")
    return value


def game_pk(category_id: int) -> str:
    """The pk shared by all of a game's sets."""
    return f"GAME#{require_id('category_id', category_id)}"


def set_pk(group_id: int) -> str:
    """The pk shared by all of a set's cards."""
    return f"SET#{require_id('group_id', group_id)}"


def card_pk(product_id: int) -> str:
    """The pk shared by a card's details and daily prices."""
    return f"CARD#{require_id('product_id', product_id)}"


def game_key(category_id: int) -> tuple[str, str]:
    """Key for a game row. Query ``pk == GAMES`` to list every game."""
    return (GAMES_PK, f"GAME#{require_id('category_id', category_id)}")


def set_key(category_id: int, group_id: int) -> tuple[str, str]:
    """Key for a set row. Query ``pk == GAME#{category_id}`` to list a game's sets."""
    return (game_pk(category_id), f"SET#{require_id('group_id', group_id)}")


def card_key(group_id: int, product_id: int) -> tuple[str, str]:
    """Key for a card's latest-price row. Query ``pk == SET#{group_id}`` to list a set's cards."""
    return (set_pk(group_id), f"CARD#{require_id('product_id', product_id)}")


def card_meta_key(product_id: int) -> tuple[str, str]:
    """Key for a card's details, looked up by product ID alone.

    The card page only knows the product ID, so it can't use ``card_key``, which
    also needs the set. The ingest writes the card's details to both rows.
    """
    return (card_pk(product_id), CARD_META_SK)


def price_key(product_id: int, day: date) -> tuple[str, str]:
    """Key for one day's price snapshot of a card.

    ISO dates sort lexicographically in date order, so a date range is a single
    ``between`` query on sk. Keying by day (not timestamp) makes re-runs overwrite
    instead of duplicating.
    """
    # datetime subclasses date; reject it, or the sk would include a time and
    # re-runs on the same day would stop overwriting each other.
    if not isinstance(day, date) or isinstance(day, datetime):
        raise ValueError(f"day must be a date (not datetime), got {day!r}")
    return (card_pk(product_id), f"{PRICE_SK_PREFIX}{day.isoformat()}")


def ingest_status_key() -> tuple[str, str]:
    """Key for the single row recording the last TCGCSV update that was fully saved."""
    return INGEST_STATUS_KEY
