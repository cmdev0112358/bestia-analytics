"""Read the v1 adviser snapshot. No campaign files or simulation are needed."""

import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from fractions import Fraction
from itertools import combinations
from pathlib import Path
from typing import Literal

from bestia.cards import Card, create_deck
from bestia.estimates import MIN_SAMPLE, summarize
from bestia.hand_classes import classify_hand
from bestia.policies import plans
from bestia.rounds import ExchangeView
from bestia.rules import HAND_SIZE, MODE_B, legal_exchange_sets
from bestia.strategies import baseline_exchange
from refinement.evidence import action_metrics, exchange_metrics

DATABASE = Path(__file__).resolve().parents[1] / "results/dashboard/v1/adviser.sqlite"
REVIEW = "5b85e19acf1515a9aed2387729cfb009f721c36409b125d9806128b72bb31b82"
ORIGINAL = "final_campaign_02"
FRESH = "refinement_01"
ACTIONS = {m: tuple(p.name for p in plans(m, (), ("H4",))) for m in "AB"}
EVENTS = (
    "t0",
    "t1",
    "t2",
    "t3",
    "no_declarer",
    "lone_declarer_withdraws",
    "changed",
    "accepted",
    "unavailable",
)


@contextmanager
def open_database(path: Path = DATABASE) -> Iterator[sqlite3.Connection]:
    """Fail closed on an absent file or an incompatible study."""
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro", uri=True)
    try:
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if version != 1 or db.execute("SELECT review FROM provenance").fetchall() != [
            (REVIEW,)
        ]:
            raise ValueError("Incompatible adviser data")
        db.row_factory = sqlite3.Row
        yield db
    finally:
        db.close()


def unpack(row: sqlite3.Row, source: str) -> dict | None:
    """Reconstruct one validation stratum from integer event and pair totals."""
    if source == ORIGINAL:
        payload, draws = row["original_sample"], 2500
    elif source == FRESH:
        payload, draws = row["fresh_sample"], 10000
    else:
        raise ValueError(source)
    if payload is None:
        return None
    n, counts, moments = json.loads(payload)
    names = ACTIONS[row["mode"]]
    group = {
        "n": n,
        "actions": {
            name: dict(zip(EVENTS, values, strict=True))
            for name, values in zip(names, counts, strict=True)
        },
        "pairs": dict(
            zip(("|".join(p) for p in combinations(names, 2)), moments, strict=True)
        ),
    }
    summary = summarize([(row["population"], draws, group)])
    for stats in summary["actions"].values():
        stats.update(action_metrics(stats, n))
    summary["source"] = source
    summary["exchange"] = exchange_metrics(summary) if row["mode"] == "B" else None
    return summary


def h3_options(
    hand: tuple[Card, ...],
    indicator: Card,
    table: int,
    position: int,
    prior: int,
    drawable: int | None = None,
) -> dict[int, tuple[Card, ...]]:
    """Map possible legal exchange limits to exact H3 discards before drawing."""
    classify_hand(hand, indicator)
    if (
        any(type(value) is not int for value in (table, position, prior))
        or not 5 <= table <= 10
        or not 0 <= prior < position <= table
    ):
        raise ValueError("Invalid declaration context")
    start = len(create_deck()) - table * HAND_SIZE - 1
    limit = MODE_B.max_exchange
    least = max(0, start - prior * limit)
    if drawable is not None:
        if type(drawable) is not int or not least <= drawable <= start:
            raise ValueError("Impossible remaining capacity")
        least = start = drawable
    options = {}
    for count in range(least, start + 1):
        if min(limit, count) in options:
            continue
        legal = legal_exchange_sets(hand, limit, count)
        # H3 reads only the hand, indicator and legal sets. No future calls needed.
        view = ExchangeView(
            position % table,
            0,
            table,
            hand,
            indicator,
            Fraction(1),
            MODE_B,
            (),
            (),
            count,
            legal,
        )
        options[min(limit, count)] = baseline_exchange(view)
    return options


def lookup(
    db: sqlite3.Connection,
    hand: tuple[Card, ...],
    indicator: Card,
    *,
    table: int,
    position: int,
    profile: str,
    mode: str,
    prior: int | Literal["all"],
    drawable: int | None = None,
) -> dict:
    """Return policy metadata, one coherent sample and conditional H3 advice."""
    label = classify_hand(hand, indicator).label
    if (
        type(table) is not int
        or type(position) is not int
        or not 5 <= table <= 10
        or not 1 <= position <= table
        or (prior != "all" and (type(prior) is not int or not 0 <= prior < position))
    ):
        raise ValueError("Invalid declaration context")
    if drawable is not None and (mode != "B" or prior == "all"):
        raise ValueError("Exchange capacity requires a Mode B history")
    row = db.execute(
        """SELECT * FROM decisions WHERE seats=? AND position=? AND profile=?
           AND mode=? AND hand=? AND prior=?""",
        (table, position, profile, mode, label, str(prior)),
    ).fetchone()
    if row is None:
        raise LookupError("Unknown scenario or incomplete database")
    result = dict(row)
    del result["original_sample"], result["fresh_sample"]
    sample = unpack(row, row["metrics_source"])
    result["metrics"] = sample
    result["sparse"] = row["validation_n"] < MIN_SAMPLE
    result["metrics_fallback"] = row["fresh_validation_n"] == 0 and sample is not None
    result["exchange_plan"] = (
        row["declare_plan"] if mode == "B" and sample is not None else None
    )
    result["h3_discards"] = (
        h3_options(hand, indicator, table, position, prior, drawable)
        if mode == "B" and isinstance(prior, int)
        else None
    )
    return result
