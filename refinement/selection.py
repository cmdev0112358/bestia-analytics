"""Freeze allocation keys and the evidence used to rank them, without sampling."""

import csv
import json
from collections import Counter
from pathlib import Path

import run_campaign as rc
from audit.analyze import GOOD, KEYS, MATERIAL
from bestia.sampling import digest, encode
from bestia.study_output import checksum

HERE = Path(__file__).resolve().parent
PROJECT = HERE.parent
BASE = PROJECT / "results/v6"
ORIGINAL = BASE / "final_campaign_02"
AUDIT = PROJECT / "audit"
PLAN = HERE / "selection.json"
TARGET = BASE / "refinement_01"
SIZE = 500
TRAIN = 1000
VALIDATION = 10000
SEEDS = (2026122341, 2026122342)
BENCH_SEEDS = (2026122351, 2026122352)
DESIGN = {
    "training": TRAIN,
    "validation": VALIDATION,
    "seeds": list(SEEDS),
    "workers": 4,
    "table_seed": 2026122312,
    "adaptive": False,
    "modes": ["A", "B"],
    "play": "H4",
    "exchange": "H3",
    "family_alpha": 0.05,
    "economic_margin": MATERIAL,
    "minimum_validation": 100,
}
SOURCES = [
    ORIGINAL / "campaign.json",
    ORIGINAL / "index.json",
    PROJECT / "run_campaign.py",
    *(
        AUDIT / name
        for name in (
            "AUDIT_REPORT.md",
            "audit_summary.json",
            "refinement_candidates.csv",
            "uncertainty_candidates.csv",
            "decision_reliability.csv",
            "analyze.py",
            "verify.py",
        )
    ),
    HERE / "selection.py",
]


def require(ok: bool, message: object) -> None:
    if not ok:
        raise ValueError(message)


def fingerprints() -> dict:
    result = {}
    for path in SOURCES:
        rc.safe_path(path)
        result[path.relative_to(PROJECT).as_posix()] = checksum(path)
    return result


def allocation(r: dict) -> tuple:
    return int(r["table"]), int(r["position"]), r["profile"], r["hand"]


def rows(name: str):
    with (AUDIT / f"{name}.csv").open(encoding="utf8", newline="") as stream:
        yield from csv.DictReader(stream)


def candidates(name: str) -> dict:
    data = {}
    for r in rows(name):
        key = allocation(r)
        require(key not in data and float(r["priority"]) > 0, key)
        data[key] = r
    return data


def contribution(r: dict, detail: dict, loss: bool) -> float:
    """Conservative ranking heuristic only. Scores are not projected gains."""
    mass = float(r["mass"])
    score = float(r["priority"])
    if loss:
        score += mass * max(0, float(r["regret_lower"] or 0) - MATERIAL)
    else:
        score = min(score, mass * 1.96 * float(r["margin_se"]))
    # Count the entry component only to the extent it is economically exposed.
    if detail["entry_level"] not in GOOD and detail["entry_regret_upper"]:
        score += min(
            score, mass * max(0, float(detail["entry_regret_upper"]) - MATERIAL)
        )
    return score


def build() -> dict:
    sources = fingerprints()
    audit = json.loads((AUDIT / "audit_summary.json").read_bytes())
    require(
        audit["campaign"] == checksum(ORIGINAL / "campaign.json")
        and audit["index"] == checksum(ORIGINAL / "index.json"),
        "Campaign and audit differ",
    )
    loss = candidates("refinement_candidates")
    uncertainty = candidates("uncertainty_candidates")
    universe = loss.keys() | uncertainty.keys()
    details = {}
    for r in rows("decision_reliability"):
        k = allocation(r)
        if k not in universe:
            continue
        for i, source in enumerate((loss, uncertainty)):
            item = source.get(k)
            if item and (item["mode"], item["prior"]) == (r["mode"], r["prior"]):
                require(
                    (i, k) not in details
                    and all(r[f] == item[f] for f in item.keys() & r.keys()),
                    k,
                )
                require(
                    abs(
                        float(r["mass"])
                        - audit["weights"][k[3]]
                        / 365560
                        * int(r["validation_n"])
                        / 2500
                    )
                    < 1e-12,
                    k,
                )
                details[i, k] = r
    ranked = []
    for k in sorted(universe):
        score = 0.0
        triggers = {}
        for i, (tag, source) in enumerate(
            (("economic", loss), ("uncertainty", uncertainty))
        ):
            if k in source:
                r = source[k]
                value = contribution(r, details[i, k], i == 0)
                triggers[tag] = {**r, "contribution": value}
                score += value
        ranked.append(
            {
                **dict(zip(("table", "position", "profile", "hand"), k, strict=True)),
                "score": score,
                "triggers": triggers,
            }
        )
    ranked.sort(key=lambda t: -t["score"])
    chosen = ranked[:SIZE]
    coverage = {
        "unique_candidates": len(universe),
        "overlap": len(loss.keys() & uncertainty.keys()),
        "tables": dict(sorted(Counter(t["table"] for t in chosen).items())),
        "profiles": Counter(t["profile"] for t in chosen),
    }
    for name, data in (("economic", loss), ("uncertainty", uncertainty)):
        total = sum(float(r["priority"]) for r in data.values())
        selected = [t["triggers"][name] for t in chosen if name in t["triggers"]]
        covered = sum(float(r["priority"]) for r in selected)
        coverage[name] = {
            "candidates": len(data),
            "selected": len(selected),
            "total": total,
            "covered": covered,
            "fraction": covered / total,
        }
    for label, test in (
        ("entry", lambda t: t["entry_level"] not in GOOD),
        ("sparse_training", lambda t: t["prior"] != "all" and int(t["train_n"]) < 100),
        (
            "redeal_plans",
            lambda t: bool({t["action"], t["challenger"]} & {"few", "redeal"}),
        ),
        ("exchange", lambda t: {t["action"], t["challenger"]} == {"keep", "H3"}),
        ("confirmed_loss", lambda t: float(t.get("regret_lower") or 0) > MATERIAL),
    ):
        coverage[label] = sum(
            any(test(t) for t in c["triggers"].values()) for c in chosen
        )
    return {
        "version": 1,
        "design": DESIGN,
        "sources": sources,
        "coverage": coverage,
        "contexts": chosen,
    }


def load_plan() -> dict:
    rc.safe_path(PLAN)
    seal = HERE / "selection.sha256"
    rc.safe_path(seal)
    require(
        checksum(PLAN) == seal.read_text(encoding="ascii").strip(),
        "Selection seal mismatch",
    )
    plan = json.loads(PLAN.read_bytes())
    require(
        plan["version"] == 1
        and plan["design"] == DESIGN
        and plan["sources"] == fingerprints(),
        "Design or input fingerprint changed",
    )
    require(
        len(plan["contexts"]) == len({allocation(t) for t in plan["contexts"]}) == SIZE,
        "Allocation mismatch",
    )
    return plan


def contexts_for(items: list) -> list:
    """Reconstruct only configuration and exact class weights from verified metadata."""
    batches = json.loads((ORIGINAL / "campaign.json").read_bytes())["batches"]
    catalogues = {}
    contexts = []
    for t in items:
        n, p, profile, hand = allocation(t)
        job = rc.Job(n, p, profile)
        if job not in catalogues:
            contexts_all, meta = rc.settings(job, rc.CAMPAIGN)
            path = ORIGINAL / job.name / "metadata.json"
            rc.safe_path(path)
            require(digest(meta) == batches[job.name] == checksum(path), job.name)
            catalogues[job] = {c.key.label: c for c in contexts_all}
        contexts.append(catalogues[job][hand])
    return contexts


def histories(c: rc.Context):
    for mode in "AB":
        for h in ["all", *map(str, range(c.position))]:
            yield mode, h


def original_rows(contexts: list) -> dict:
    wanted = {(c.table, c.position, c.profile, c.key.label) for c in contexts}
    result = {}
    for row in rows("decision_reliability"):
        if allocation(row) in wanted:
            key = tuple(row[k] for k in KEYS)
            require(key not in result, key)
            result[key] = row
    return result


def key_for(c: rc.Context, mode: str, h: str) -> tuple:
    return (str(c.table), str(c.position), c.profile, mode, c.key.label, h)


if __name__ == "__main__":
    data = build()
    for path, text in ((PLAN, encode(data)), (HERE / "selection.sha256", digest(data))):
        rc.safe_path(path)
        if path.exists():
            require(path.read_bytes() == text.encode(), f"Refusing to replace {path}")
        else:
            with path.open("xb") as file:
                file.write(text.encode())
    print(digest(load_plan()), data["coverage"])
