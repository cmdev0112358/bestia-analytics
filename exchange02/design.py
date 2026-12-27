"""Prospective exchange allocation, fixed independently of the second validation."""

import json
from collections import Counter

from audit.analyze import MATERIAL
from bestia.sampling import digest, encode
from bestia.study_output import checksum
from refinement.selection import BASE, ORIGINAL, PROJECT, allocation, require

from .diagnose import COHORT, HERE, inputs, project, seal

PLAN = HERE / "selection.json"
TARGET = BASE / "refinement_02"
REPORT = BASE / "refinement_02_review"
SEEDS = (2026122561, 2026122562)
BENCH_SEEDS = (2026122571, 2026122572)
TRAIN = 2500
WORKERS = 4
BENCH_SIZE = 40
BENCH_COUNTS = (256, 1024)


def cohort() -> dict:
    data = json.loads(COHORT.read_bytes())
    require(data["sources"] == inputs(), "Diagnostic sources changed")
    return data


def ranked(data: dict) -> list:
    items = []
    for t in data["contexts"]:
        cells = [
            c for c in t["cells"] if abs(c["exchange"]) > MATERIAL and c["changed"]
        ]
        if not cells:
            continue

        def value(c: dict) -> float:
            return (
                c["mass"]
                * (abs(c["exchange"]) - MATERIAL)
                * (2 if c["exchange"] < 0 else 1)
            )

        score = sum(map(value, cells))
        reverse = any(c["exchange"] < 0 for c in cells)
        extra = any(not project(c, 10000) and project(c, 20000) for c in cells)
        validation = 30000 if reverse else 20000 if extra else 10000
        items.append(
            {
                **{k: t[k] for k in ("table", "position", "profile", "hand")},
                "score": score,
                "train": TRAIN,
                "validation": validation,
                "histories": {c["prior"]: c["action"] for c in cells},
            }
        )
    return sorted(items, key=lambda t: (-t["score"], allocation(t)))


def benchmark(items: list) -> list:
    ordered = sorted(items, key=allocation)
    return [
        dict(
            ordered[(2 * i + 1) * len(ordered) // (2 * BENCH_SIZE)],
            train=BENCH_COUNTS[0],
            validation=BENCH_COUNTS[1],
        )
        for i in range(BENCH_SIZE)
    ]


def fingerprints() -> dict:
    files = [
        COHORT,
        ORIGINAL / "campaign.json",
        PROJECT / "run_campaign.py",
        *(
            HERE / name
            for name in (
                "diagnose.py",
                "design.py",
                "launch.py",
                "worker.py",
                "compare.py",
            )
        ),
        *(
            PROJECT / p
            for p in (
                "audit/analyze.py",
                "audit/verify.py",
                "dashboard/data.py",
                "dashboard/prepare.py",
                "refinement/evidence.py",
                "refinement/selection.py",
                "refinement/launch.py",
            )
        ),
    ]
    return {f.relative_to(PROJECT).as_posix(): checksum(f) for f in files}


def specification(items: list, bench: bool) -> dict:
    return {
        "schema": 2,
        "benchmark": bench,
        "sources": fingerprints(),
        "workers": WORKERS,
        "seeds": list(BENCH_SEEDS if bench else SEEDS),
        "mode": "B",
        "margin": MATERIAL,
        "alpha": 0.05,
        "items": items,
    }


def load_plan() -> dict:
    spec = json.loads(PLAN.read_bytes())
    require(
        checksum(PLAN)
        == (HERE / "selection.sha256").read_text().strip()
        == digest(spec),
        "Selection seal mismatch",
    )
    require(
        spec == specification(ranked(cohort()), False),
        "Selection, code or input changed",
    )
    return spec


def total(spec: dict) -> int:
    return sum(t["train"] + t["validation"] for t in spec["items"])


if __name__ == "__main__":
    spec = specification(ranked(cohort()), False)
    seal(PLAN, encode(spec))
    seal(HERE / "selection.sha256", digest(spec))
    print(
        len(spec["items"]), total(spec), Counter(t["validation"] for t in spec["items"])
    )
