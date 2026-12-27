"""Build the read-only adviser snapshot from the sealed study and review."""

import csv
import json
import sqlite3
from collections.abc import Iterator
from contextlib import closing
from itertools import combinations, groupby
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

import run_campaign as rc
from audit.analyze import CELLS, KEYS
from bestia.sampling import digest, encode, population
from bestia.study_output import checksum
from bestia.study_runner import reduce_blocks
from refinement.compare import REPORT
from refinement.evidence import side
from refinement.launch import specification, verify_stage
from refinement.selection import (
    AUDIT,
    ORIGINAL,
    SIZE,
    TARGET,
    TRAIN,
    VALIDATION,
    load_plan,
    require,
)

from .data import ACTIONS, DATABASE, EVENTS, FRESH, REVIEW

SCHEMA = """
PRAGMA user_version=1;
CREATE TABLE provenance (campaign TEXT, campaign_index TEXT, selection TEXT,
                         frozen TEXT, review TEXT, engine TEXT);
CREATE TABLE decisions (
    seats INTEGER, position INTEGER, profile TEXT, mode TEXT, hand TEXT, prior TEXT,
    population INTEGER, original_action TEXT, action TEXT, entry TEXT, declare_plan TEXT,
    recommendation_source TEXT, metrics_source TEXT, status TEXT, needs_review INTEGER,
    level TEXT, entry_level TEXT, training_fallback INTEGER, train_n INTEGER,
    validation_n INTEGER, frequency REAL, metrics_frequency REAL, mass REAL,
    original_train_n INTEGER, original_validation_n INTEGER, original_level TEXT,
    original_entry_level TEXT, original_regret_lower REAL, original_equivalent TEXT,
    fresh_train_n INTEGER, fresh_validation_n INTEGER, proposal TEXT, opposed INTEGER,
    paired_gain REAL, paired_gain_se REAL, gain_lower REAL, gain_upper REAL,
    original_sample TEXT, fresh_sample TEXT,
    PRIMARY KEY (seats,position,profile,mode,hand,prior)
) WITHOUT ROWID;
"""


def read(path: Path) -> dict:
    return json.loads(path.read_bytes())


def rows(path: Path) -> Iterator[dict]:
    with path.open(encoding="utf8", newline="") as stream:
        yield from csv.DictReader(stream)


def key(row: dict) -> tuple:
    return tuple(row[k] for k in KEYS)


def verify_inputs(db: sqlite3.Connection) -> tuple:
    plan = load_plan()
    campaign = read(ORIGINAL / "campaign.json")
    index = read(ORIGINAL / "index.json")
    require(index["campaign"] == digest(campaign), "Campaign mismatch")
    require(checksum(REPORT / "review.json") == REVIEW, "Unknown review")
    review = read(REPORT / "review.json")
    for folder, hashes in (
        (REPORT, review["files"]),
        (AUDIT.parent / "refinement", review["analysis_sources"]),
    ):
        for name, expected in hashes.items():
            require(checksum(folder / name) == expected, name)
    spec = read(TARGET / "campaign.json")
    frozen = read(TARGET / "frozen.json")
    complete = read(TARGET / "complete.json")
    require(
        spec == specification(plan, False)
        and review["selection"] == digest(plan)
        and frozen["campaign"] == complete["campaign"] == digest(spec)
        and digest(frozen) == review["frozen"] == complete["frozen"]
        and checksum(TARGET / "complete.json") == review["completion"],
        "Refinement mismatch",
    )
    for stage, count, signature, hashes in (
        ("train", TRAIN, digest(spec), frozen["training"]),
        ("validation", VALIDATION, digest(frozen), complete["validation"]),
    ):
        require(verify_stage(TARGET, stage, count, SIZE, signature) == hashes, stage)
    sources = read(ORIGINAL / rc.GRID[0].name / "metadata.json")["sources"]
    for module, expected in sources.items():
        path = AUDIT.parent / "src/bestia" / (module + ".py")
        require(checksum(path) == expected, path)
    db.execute(
        "INSERT INTO provenance VALUES (?,?,?,?,?,?)",
        (
            digest(campaign),
            checksum(ORIGINAL / "index.json"),
            digest(plan),
            review["frozen"],
            REVIEW,
            encode(sources),
        ),
    )
    allocations = {tuple(a): i for i, a in enumerate(spec["allocations"])}
    return campaign["batches"], index["batches"], sources, allocations, frozen


def pack(mode: str, group: dict | None) -> str | None:
    if group is None:
        return None
    names = ACTIONS[mode]
    events = group["actions"]
    pairs = group["pairs"]
    require(set(events) == set(names), "Unexpected actions")
    counts = [[events[name].get(e, 0) for e in EVENTS] for name in names]
    moments = [pairs[f"{a}|{b}"] for a, b in combinations(names, 2)]
    return encode([group["n"], counts, moments])


def samples(folder: Path, index: int, signature: str, draws: int) -> dict:
    block = rc.recover(folder / f"validation-{index:03}.z", signature, draws)
    return {
        (mode, h): group
        for mode in "AB"
        for h, group in reduce_blocks([block], mode).items()
    }


def decision(
    row: dict,
    old: dict,
    choice: dict,
    change: dict,
    fresh: dict,
    original_sample: dict,
    fresh_sample: dict,
) -> tuple:
    """Keep the original policy unless the predeclared review accepted a change."""
    ids = key(row)
    accepted = change.get("accepted") == "True"
    original_n = original_sample.get("n", 0)
    fresh_n = fresh_sample.get("n", 0)
    selected = fresh["trained"] if accepted else choice
    action = selected["winner"]
    require(
        ids == key(old)
        and row["original_action"] == old["action"] == choice["winner"]
        and row["action"] == action
        and row["entry"] == side(action)
        and row["recommendation_source"] == (FRESH if accepted else rc.FINAL)
        and row["metrics_source"] == (FRESH if fresh_n else rc.FINAL)
        and int(old["validation_n"]) == original_n
        and int(row["validation_n"]) == int(row["effective"]) == (fresh_n or original_n)
        and row["status"] == change.get("status", "not_selected")
        and accepted == (action != old["action"]) == (row["status"] == "accepted"),
        ids,
    )
    if change:
        require(
            int(change["validation_n"]) == fresh_n
            and change["action"] == action
            and fresh["trained"]["winner"] == change["trained_action"]
            and fresh["train_n"] == int(change["train_n"]),
            ids,
        )
    opposed = (
        change["opposed"] == "True" if fresh_n else float(old["regret_lower"] or 0) > 0
    )
    return (
        *ids,
        row["population"],
        old["action"],
        action,
        row["entry"],
        selected["declare"],
        row["recommendation_source"],
        row["metrics_source"],
        row["status"],
        row["needs_review"] == "True",
        row["level"],
        row["entry_level"],
        row["training_fallback"] == "True",
        row["train_n"],
        row["validation_n"],
        row["frequency"],
        row["metrics_frequency"],
        row["mass"],
        old["train_n"],
        original_n,
        old["level"],
        old["entry_level"],
        old["regret_lower"] or None,
        old["equivalent"],
        fresh.get("train_n"),
        fresh_n if change else None,
        change.get("trained_action"),
        opposed,
        *(
            change.get(k) or None
            for k in ("paired_gain", "paired_gain_se", "gain_lower", "gain_upper")
        ),
        pack(row["mode"], original_sample or None),
        pack(row["mode"], fresh_sample or None),
    )


def populate(db: sqlite3.Connection) -> None:
    db.executescript(SCHEMA)
    signatures, stamps, sources, allocations, frozen = verify_inputs(db)
    digest_value = digest(frozen)
    weights = {c.label: population().count(c) for c in population().classes}
    changes = {key(r): r for r in rows(REPORT / "comparisons.csv")}
    require(len(changes) == len(frozen["choices"]) == 5964, "Review grid")
    joined = zip(
        rows(REPORT / "recommendations.csv"),
        rows(AUDIT / "decision_reliability.csv"),
        strict=True,
    )
    batches = groupby(joined, lambda pair: key(pair[0])[:3])
    for job, (ids, batch) in zip(rc.GRID, batches, strict=True):
        require(ids == (str(job.table), str(job.position), job.profile), ids)
        folder = ORIGINAL / job.name
        signature = signatures[job.name]
        require(checksum(folder / "complete.json") == stamps[job.name], job.name)
        marker = read(folder / "complete.json")
        require(marker["schema_version"] == "1.0", job.name)
        for name in rc.FILES:
            require(checksum(folder / name) == marker["sha256"][name], folder / name)
        meta = read(folder / "metadata.json")
        selection = read(folder / "selection.json")
        require(
            digest(meta) == signature == selection["manifest"]
            and not selection["extra"]
            and meta["sources"] == sources
            and meta["population"] == weights
            and meta["dealer"] == 0
            and meta["validation"] == 2500,
            job.name,
        )
        records = {key(r)[3:]: (r, old) for r, old in batch}
        require(len(records) == 2 * len(weights) * (job.position + 1), job.name)
        for i, (hand, weight) in enumerate(weights.items()):
            original = samples(folder, i, signature, rc.CAMPAIGN.validation)
            target = allocations.get((job.table, job.position, job.profile, hand))
            refined = (
                {}
                if target is None
                else samples(TARGET, target, digest_value, VALIDATION)
            )
            for mode in "AB":
                prefix = (job.position, job.profile, mode, hand)
                choices = selection["choices"]
                default = choices[encode((*prefix, "all"))]
                for h in ("all", *map(str, range(job.position))):
                    row, old = records[mode, hand, h]
                    choice = choices.get(encode((*prefix, h)))
                    require(
                        int(row["population"]) == weight
                        and (choice is None) == (old["fallback"] == "True"),
                        key(row),
                    )
                    change = changes.pop(key(row), {})
                    require(bool(change) == (target is not None), key(row))
                    values = decision(
                        row,
                        old,
                        choice or default,
                        change,
                        frozen["choices"].get(encode(key(row)), {}),
                        original.get((mode, h), {}),
                        refined.get((mode, h), {}),
                    )
                    db.execute(
                        f"INSERT INTO decisions VALUES ({','.join('?' * len(values))})",
                        values,
                    )
    counts = db.execute(
        "SELECT count(*),sum(action<>original_action) FROM decisions"
    ).fetchone()
    require(not changes and counts == (CELLS, 197), counts)
    db.commit()
    db.execute("VACUUM")
    require(
        db.execute("PRAGMA integrity_check").fetchall() == [("ok",)],
        "Database integrity",
    )


def main() -> None:
    start = perf_counter()
    DATABASE.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=DATABASE.parent) as temp:
        path = Path(temp) / DATABASE.name
        with closing(sqlite3.connect(path)) as db:
            populate(db)
        path.replace(DATABASE)
    print(
        f"{DATABASE.name}: {DATABASE.stat().st_size:,} bytes in {perf_counter() - start:.2f} s"
    )
    print(f"Peak process memory: {rc.peak_bytes() / rc.MIB:.1f} MiB")
    print(f"SHA-256: {checksum(DATABASE)}")


if __name__ == "__main__":
    main()
