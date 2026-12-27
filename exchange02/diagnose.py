"""Reconstruct the exchange cohort and every audit gate from sealed observations."""

import json
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path
from statistics import median

import run_campaign as rc
from audit.analyze import (
    CELLS,
    GOOD,
    INC,
    LOW,
    MATERIAL,
    Z,
    canonical,
    classify,
    grade,
    radius,
)
from bestia.estimates import gap
from bestia.sampling import digest, encode, population
from bestia.study_output import checksum
from dashboard.data import DATABASE, FRESH, REVIEW, open_database, unpack
from dashboard.data import ORIGINAL as INITIAL
from dashboard.prepare import pack, rows
from refinement.compare import REPORT
from refinement.selection import ORIGINAL, TARGET, allocation, require
from web_app import SNAPSHOT

HERE = Path(__file__).resolve().parent
COHORT = HERE / "diagnostic.json"
CSV = REPORT / "recommendations.csv"
EXAMPLE = (10, 10, "usual", "t1_high_asso_asso0_tre0")


def gates(job: rc.Job, hand: str, prior: str, winner: str, s: dict) -> dict:
    """Retain the individual contrasts, including the shared multiplicity penalty."""
    n = s["n"]
    distinct = {}
    for rival in s["actions"]:
        name = canonical(rival, hand, prior, job.table - job.position)
        if name != canonical(winner, hand, prior, job.table - job.position):
            distinct.setdefault(name, rival)
    k = len(distinct)
    result = {}
    for name, rival in distinct.items():
        d, se = gap(s, winner, rival)
        span = 2 if name == "fold" else 4
        support = n * ((n - 1) * se**2 + d * d) / (span / 2) ** 2
        half = radius(se, span, n, k)
        result[name] = {
            "d": d,
            "se": se,
            "support": support,
            "span": span,
            "half": half,
            "robust": d > half,
            "adjusted": se > 0 and d > Z[k] * se,
            "supported": support >= 10 - 1e-10,
            "nominal": se > 0 and d > 1.96 * se,
        }
    return result


def target(r: dict) -> bool:
    return (
        r["mode"] == "B"
        and r["prior"] != "all"
        and r["entry"] == "enter"
        and r["entry_level"] in GOOD
        and r["level"] in (LOW, INC)
    )


def project(cell: dict, draws: int) -> bool:
    """Plug in the historical means and per-draw variances, holding policy fixed."""
    n = round(draws * cell["frequency"])
    if n < 100:
        return False
    factor = (cell["validation_n"] / n) ** 0.5
    return (
        grade(
            [(v["d"], v["se"] * factor, v["span"]) for v in cell["contrasts"].values()],
            n,
        )[0]
        in GOOD
    )


def analyze(row: dict, db_row: sqlite3.Row, group: dict, training: dict) -> dict:
    table, pos, profile, hand = allocation(row)
    job = rc.Job(table, pos, profile)
    h, a = row["prior"], row["action"]
    other = "keep" if a == "H3" else "H3"
    source = row["metrics_source"]
    sample = "fresh_sample" if source == FRESH else "original_sample"
    require(pack("B", group) == db_row[sample], "Archived sample differs")
    s = unpack(db_row, source)
    n = s["n"]
    audit = classify(job, hand, h, n, {"winner": a}, s["actions"], s["pairs"])
    for key in ("entry_level", "level"):
        require(audit[key] == row[key] == db_row[key], (job, hand, h, key))
    for key in ("action", "original_action", "metrics_source", "recommendation_source"):
        require(row[key] == db_row[key], key)
    require(
        n == int(row["validation_n"]) == db_row["validation_n"]
        and training["n"] == int(row["train_n"]) == db_row["train_n"],
        "Observation counts",
    )
    frequency = n / s["draws"]
    mass = s["population"] / 365560 * frequency
    require(
        abs(mass - float(row["mass"])) < 1e-12
        and abs(frequency - float(row["frequency"])) < 1e-12,
        "History weighting mismatch",
    )
    v = gates(job, hand, h, a, s)
    require(other in v, "Structurally identical exchange in target")
    x = v[other]
    e = group["actions"]["H3"]
    d, se = x["d"], x["se"]
    passes = [t for name, t in v.items() if name != other]
    return {
        "prior": h,
        "action": a,
        "original_action": row["original_action"],
        "source": source,
        "policy_source": row["recommendation_source"],
        "grade": row["level"],
        "entry": row["entry_level"],
        "train_n": training["n"],
        "validation_n": n,
        "frequency": frequency,
        "mass": mass,
        "training_pair": training["pairs"]["keep|H3"],
        "validation_pair": group["pairs"]["keep|H3"],
        "exchange": d,
        "paired_se": se,
        "contrasts": v,
        "opposed": bool(db_row["opposed"]),
        "changed": e.get("changed", 0),
        "limited": e.get(f"limited:{pos % table}", 0),
        "discarded": [e.get(f"exchange:{pos % table}:{i}", 0) for i in range(3)],
        "capacity_possible": 39 - 3 * table - 2 * int(h) < 2,
        "pass_gate_failed": any(not (t["adjusted"] and t["supported"]) for t in passes),
        "isolated_exchange_grade": grade([(d, se, 4)], n)[0],
        "keep_ev": s["actions"]["keep"]["ev"],
        "h3_ev": s["actions"]["H3"]["ev"],
        "keep_risk": s["actions"]["keep"]["risk"],
        "h3_risk": s["actions"]["H3"]["risk"],
        "support": x["support"],
        "adjusted": x["adjusted"],
        "nominal": x["nominal"],
        "supported": x["supported"],
        "robust": x["robust"],
    }


def inputs() -> dict:
    require(
        checksum(REPORT / "review.json") == REVIEW and checksum(DATABASE) == SNAPSHOT,
        "Unexpected review or SQLite snapshot",
    )
    review = json.loads((REPORT / "review.json").read_bytes())
    require(checksum(CSV) == review["files"][CSV.name], "Recommendations changed")
    return {"review": REVIEW, "snapshot": SNAPSHOT, "csv": review["files"][CSV.name]}


def build() -> dict:
    sources = inputs()
    grouped = defaultdict(list)
    total = entering = 0.0
    count = 0
    for r in rows(CSV):
        count += 1
        if r["mode"] == "B" and r["prior"] != "all":
            total += float(r["mass"])
            if r["entry"] == "enter" and r["entry_level"] in GOOD:
                entering += float(r["mass"])
        if target(r):
            grouped[allocation(r)].append(r)
    require(count == CELLS, "Incomplete recommendations")
    index = {c.label: i for i, c in enumerate(population().classes)}
    signatures = json.loads((ORIGINAL / "campaign.json").read_bytes())["batches"]
    spec = json.loads((TARGET / "campaign.json").read_bytes())
    fresh = {tuple(key): i for i, key in enumerate(spec["allocations"])}
    contexts = []
    with open_database() as db:
        for key, records in sorted(grouped.items()):
            table, pos, profile, hand = key
            job = rc.Job(table, pos, profile)
            cache = {}
            for stage, field in (
                ("train", "recommendation_source"),
                ("validation", "metrics_source"),
            ):
                for source in {r[field] for r in records}:
                    if source == INITIAL:
                        root, idx, sig = (
                            ORIGINAL / job.name,
                            index[hand],
                            signatures[job.name],
                        )
                        size = 250 if stage == "train" else 2500
                    else:
                        require(source == FRESH, source)
                        root, idx = TARGET, fresh[key]
                        sig = (
                            digest(spec)
                            if stage == "train"
                            else checksum(TARGET / "frozen.json")
                        )
                        size = 1000 if stage == "train" else 10000
                    cache[stage, source] = rc.recover(
                        root / f"{stage}-{idx:03}.z", sig, size
                    )["B"]
            cells = []
            for r in records:
                h = r["prior"]
                db_row = db.execute(
                    "SELECT * FROM decisions WHERE seats=? AND position=? AND profile=? AND mode='B' AND hand=? AND prior=?",
                    (*key, h),
                ).fetchone()
                cells.append(
                    analyze(
                        r,
                        db_row,
                        cache["validation", r["metrics_source"]][h],
                        cache["train", r["recommendation_source"]][h],
                    )
                )
            require(len({c["prior"] for c in cells}) == len(cells), key)
            contexts.append(
                {
                    "table": table,
                    "position": pos,
                    "profile": profile,
                    "hand": hand,
                    "cells": cells,
                }
            )
    return {
        "sources": sources,
        "conditional_mass": total,
        "reliable_enter_mass": entering,
        "contexts": contexts,
    }


def summarize(data: dict) -> dict:
    contexts = data["contexts"]
    cells = [c for t in contexts for c in t["cells"]]
    result = {"contexts": len(contexts), "decisions": len(cells)}
    for key in ("frequency", "mass"):
        weights = sorted(
            (sum(c[key] for c in t["cells"]) for t in contexts), reverse=True
        )
        result[key] = sum(weights)
        result[key + "_top500"] = sum(weights[:500]) / sum(weights)
    result["conditional_fraction"] = result["mass"] / data["conditional_mass"]
    result["reliable_enter_fraction"] = result["mass"] / data["reliable_enter_mass"]
    for field in ("entry", "grade", "action", "source", "isolated_exchange_grade"):
        result[field] = Counter(c[field] for c in cells)
    result["gates"] = Counter()
    for c in cells:
        d, se = c["exchange"], c["paired_se"]
        flags = {
            "train_below_100": c["train_n"] < 100,
            "validation_below_100": c["validation_n"] < 100,
            "below_materiality": abs(d) <= MATERIAL,
            "inside_margin_95": abs(d) + 1.96 * se <= MATERIAL,
            "nominal_overlap": abs(d) <= 1.96 * se,
            "nominal_reverse": d < -1.96 * se,
            "reverse": d < 0,
            "sample_tie": d == se == 0,
            "pass_gate_failed": c["pass_gate_failed"],
            "capacity_possible": c["capacity_possible"],
            "capacity_seen": c["limited"] > 0,
            "never_changed": not c["changed"],
            "support_failure": not c["supported"],
            "opposed": c["opposed"],
            "exchange_high_failed": not c["robust"],
        }
        result["gates"].update({k: int(v) for k, v in flags.items()})
        result["gates"][
            f"{c['grade']}: adjusted={c['adjusted']}, support={c['supported']}, pass_failed={c['pass_gate_failed']}"
        ] += 1
    result["median_training"] = median(c["train_n"] for c in cells)
    result["median_validation"] = median(c["validation_n"] for c in cells)
    result["limited_draws"] = sum(c["limited"] for c in cells)
    result["eligible_draws"] = sum(c["validation_n"] for c in cells)
    result["example"] = next(
        c
        for t in contexts
        if allocation(t) == EXAMPLE
        for c in t["cells"]
        if c["prior"] == "5"
    )
    return result


def seal(path: Path, content: str) -> None:
    rc.safe_path(path)
    if path.exists():
        require(path.read_bytes() == content.encode(), f"Refusing to overwrite {path}")
    else:
        with path.open("xb") as file:
            file.write(content.encode())


if __name__ == "__main__":
    data = build()
    report = json.dumps(summarize(data), indent=2, allow_nan=False)
    seal(COHORT, encode(data))
    seal(HERE / "diagnostic_summary.json", report)
    print(report)
