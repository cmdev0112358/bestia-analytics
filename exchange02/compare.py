"""Audit completed frozen exchange comparisons without updating production."""

import csv
import json
import sqlite3
from collections import Counter
from contextlib import closing
from math import sqrt
from pathlib import Path
from tempfile import mkdtemp

import run_campaign as rc
from audit.analyze import GOOD, MATERIAL, classify, grade
from bestia.estimates import gap, summarize
from bestia.sampling import digest, encode
from bestia.study_output import checksum
from dashboard.data import ACTIONS, EVENTS, open_database
from dashboard.prepare import pack
from refinement.evidence import decision, exchange_metrics
from refinement.selection import BASE, allocation, contexts_for, require

from .design import REPORT, TARGET, cohort, load_plan
from .launch import freeze, marker, read_block


def assess(
    job: rc.Job,
    hand: str,
    prior: str,
    frozen: dict,
    s: dict | None,
    family: int,
    current_level: str,
) -> dict:
    """Apply the original simultaneous economic rule within the entering family."""
    current = frozen["current"]
    candidate = frozen["candidate"]
    require({current, candidate} <= {"keep", "H3"}, "Not an exchange comparison")
    result = decision(
        job,
        hand,
        "B",
        prior,
        {
            "original": current,
            "original_level": current_level,
            "trained": {"winner": candidate},
            "train_n": frozen["n"],
            "fallback": not frozen["n"],
        },
        s,
        max(1, family),
    )
    if result["accepted"]:
        require(result["entry_level"] in GOOD, "Accepted plan lacks entry support")
    return result


def exchange(s: dict, joint: dict, action: str) -> dict:
    """Keep minus H3 risk uses all matched draws, including cancellations."""
    n = s["n"]
    counts = Counter(joint)
    a, b = counts["risk_10"], counts["risk_01"]
    reduction = (a - b) / n
    se = sqrt(max(0, (a + b) - n * reduction**2) / (n * (n - 1))) if n > 1 else None
    metrics = exchange_metrics(s)
    require(
        abs(metrics["risk_reduction_pp"] - 100 * reduction) < 1e-10, "Risk mismatch"
    )
    d, err = gap(s, "H3", "keep")
    other = "H3" if action == "keep" else "keep"
    return {
        **metrics,
        "paired_risk_se_pp": 100 * se if se is not None else None,
        **{
            k: counts[k]
            for k in (
                "risk_00",
                "risk_01",
                "risk_10",
                "risk_11",
                "capacity_0",
                "capacity_1",
                "capacity_2",
                "different",
            )
        },
        "nominal_ev_excludes_zero": err is not None and err > 0 and abs(d) > 1.96 * err,
        "material_point_difference": abs(d) > MATERIAL,
        "within_entry_level": grade([(*gap(s, action, other), 4)], n)[0],
    }


def verified(root: Path, spec: dict, contexts: list) -> dict:
    """Reconstruct every choice from training before reading the validation stage."""
    for name in ("campaign", "frozen", "complete"):
        rc.safe_path(root / f"{name}.json")
    require(checksum(root / "campaign.json") == digest(spec), "Campaign mismatch")
    frozen = freeze(root, spec, contexts)
    require(
        checksum(root / "frozen.json") == digest(frozen), "Training or freeze changed"
    )
    complete = marker(root, spec, frozen, contexts)
    require(checksum(root / "complete.json") == digest(complete), "Validation changed")
    return frozen


def comparison(
    old: sqlite3.Row,
    cell: dict,
    trained: dict,
    group: dict | None,
    draws: int,
    family: int,
) -> dict:
    job = rc.Job(old["seats"], old["position"], old["profile"])
    hand, h = old["hand"], old["prior"]
    s = summarize([(old["population"], draws, group)]) if group else None
    result = assess(job, hand, h, trained, s, family, cell["grade"])
    row = {
        "candidate": trained["candidate"],
        "fresh_train_n": trained["n"],
        "fresh_validation_n": s["n"] if s else 0,
        "draws": draws,
        "proposal_status": result["status"],
        "accepted": result["accepted"],
        "final_action": result["action"],
        "recommendation_source": TARGET.name
        if result["accepted"]
        else old["recommendation_source"],
        "metrics_source": TARGET.name if s else None,
        "policy_train_n": trained["n"] if result["accepted"] else old["train_n"],
        "fresh_frequency": s["n"] / draws if s else 0,
        "fresh_training_missing": not trained["n"],
        "final_level": result["level"],
        "final_entry_level": result["entry_level"],
        "current_on_fresh_level": result["original_on_fresh_level"],
        "current_on_fresh_entry": result["original_on_fresh_entry_level"],
        "candidate_level": result["trained_level"],
        "candidate_entry": result["trained_entry_level"],
        **{
            k: result[k]
            for k in (
                "opposed",
                "needs_review",
                "paired_gain",
                "paired_gain_se",
                "gain_lower",
                "gain_upper",
            )
        },
    }
    if s is None:
        return row
    a = result["action"]
    original = old["original_action"]
    history = classify(
        job, hand, h, s["n"], {"winner": original}, s["actions"], s["pairs"]
    )
    row.update(
        original_on_fresh_level=history["level"],
        original_on_fresh_entry=history["entry_level"],
    )
    for label, arm in (
        ("original", original),
        ("current", old["action"]),
        ("candidate", trained["candidate"]),
        ("final", a),
        ("keep", "keep"),
        ("H3", "H3"),
    ):
        for metric in ("ev", "ev_se", "risk", "risk_se"):
            row[f"{label}_fresh_{metric}"] = s["actions"][arm][metric]
    for label, base in (("original", original), ("current", old["action"])):
        change, error = gap(s, a, base) if a != base else (0.0, 0.0)
        row[f"final_minus_{label}"] = change
        row[f"final_minus_{label}_se"] = error
    return {**row, **exchange(s, group["joint"], a)}


def collect(root: Path, spec: dict, contexts: list, frozen: dict, data: dict) -> tuple:
    """Join all baseline targets. Non-target keys never acquire a new policy."""
    selected = {allocation(t): i for i, t in enumerate(spec["items"])}
    results = []
    samples = []
    signature = digest(frozen)
    with open_database() as db:
        for t in data["contexts"]:
            key = allocation(t)
            i = selected.get(key)
            choices = {} if i is None else frozen["choices"][i]
            if choices:
                item = spec["items"][i]
                draws = item["validation"]
                groups = read_block(
                    root / f"validation-{i:03}.z", signature, contexts[i], draws
                )
            for cell in t["cells"]:
                h = cell["prior"]
                old = db.execute(
                    "SELECT * FROM decisions WHERE seats=? AND position=? AND profile=? AND mode='B' AND hand=? AND prior=?",
                    (*key, h),
                ).fetchone()
                require(
                    old["action"] == cell["action"] and old["level"] == cell["grade"],
                    "Incumbent mismatch",
                )
                row = {
                    "table": key[0],
                    "position": key[1],
                    "profile": key[2],
                    "mode": "B",
                    "hand": key[3],
                    "prior": h,
                    "mass": cell["mass"],
                    "original_action": old["original_action"],
                    "original_level": old["original_level"],
                    "original_entry_level": old["original_entry_level"],
                    "current_action": old["action"],
                    "current_level": old["level"],
                    "current_entry_level": old["entry_level"],
                    "current_source": old["recommendation_source"],
                    "current_metrics_source": old["metrics_source"],
                    "recommendation_source": old["recommendation_source"],
                    "metrics_source": old["metrics_source"],
                    "policy_train_n": old["train_n"],
                    "previous_validation_n": old["validation_n"],
                    "previous_train_n": old["train_n"],
                    "previous_keep_ev": cell["keep_ev"],
                    "previous_h3_ev": cell["h3_ev"],
                    "previous_keep_risk": cell["keep_risk"],
                    "previous_h3_risk": cell["h3_risk"],
                    "previous_exchange_level": cell["isolated_exchange_grade"],
                    "final_action": old["action"],
                    "final_level": old["level"],
                    "final_entry_level": old["entry_level"],
                    "proposal_status": "not_selected",
                    "accepted": False,
                }
                if h in choices:
                    require(
                        old["action"] == choices[h]["current"],
                        "Frozen incumbent mismatch",
                    )
                    group = groups.get(h)
                    row.update(
                        comparison(
                            old, cell, choices[h], group, draws, frozen["family"]
                        )
                    )
                    samples.append(
                        (
                            *key,
                            h,
                            draws,
                            pack("B", group),
                            encode(group["joint"]) if group else None,
                            encode(row),
                        )
                    )
                results.append(row)
    require(
        len(samples) == sum(len(t["histories"]) for t in spec["items"]),
        "Missing comparisons",
    )
    return results, samples


def summary(rows: list, data: dict) -> dict:
    """Never let an entry downgrade, missing history or deferral look like resolution."""
    mass = sum(r["mass"] for r in rows)
    unresolved = [
        r
        for r in rows
        if r["final_level"] not in GOOD or r["final_entry_level"] not in GOOD
    ]
    remaining = sum(r["mass"] for r in unresolved)
    accepted = [r for r in rows if r["accepted"]]
    observed = [r for r in rows if r.get("paired_gain") is not None]
    observed_mass = sum(r["mass"] for r in observed)
    return {
        "cohort": len(rows),
        "cohort_mass": mass,
        "unresolved": len(unresolved),
        "remaining_percent": 100 * remaining / mass,
        "remaining_percent_of_baseline_reliable_entries": 100
        * remaining
        / data["reliable_enter_mass"],
        "remaining_percent_of_conditional_mode_b": 100
        * remaining
        / data["conditional_mass"],
        "entry_no_longer_supported": sum(
            r["final_entry_level"] not in GOOD for r in rows
        ),
        "status": Counter(r["proposal_status"] for r in rows),
        "original_levels": Counter(r["original_level"] for r in rows),
        "current_levels": Counter(r["current_level"] for r in rows),
        "final_levels": Counter(r["final_level"] for r in rows),
        "current_exchange_levels": Counter(r["previous_exchange_level"] for r in rows),
        "fresh_exchange_levels": Counter(
            r.get("within_entry_level", "not_evaluated") for r in rows
        ),
        "accepted": len(accepted),
        "weighted_fresh_coverage_percent": 100 * observed_mass / mass,
        "accepted_percent_by_mass": 100 * sum(r["mass"] for r in accepted) / mass,
        "accepted_transitions": Counter(
            r["current_action"] + "->" + r["final_action"] for r in accepted
        ),
        "weighted_accepted_gain": sum(r["mass"] * r["paired_gain"] for r in accepted)
        / mass,
        "simultaneous_gain_floor": sum(r["mass"] * r["gain_lower"] for r in accepted)
        / mass,
        "weighted_frozen_candidate_gain_observed": (
            sum(r["mass"] * r["paired_gain"] for r in observed) / observed_mass
            if observed_mass
            else None
        ),
    }


def sidecar(out: Path, samples: list, signature: str) -> None:
    """Separate v2 extension keyed by the v1 partition, class and prior."""
    with closing(sqlite3.connect(out / "exchange.sqlite")) as db:
        db.execute("""CREATE TABLE exchange (
          seats INTEGER, position INTEGER, profile TEXT, hand TEXT, prior TEXT,
          draws INTEGER, sample TEXT, joint TEXT, comparison TEXT,
          PRIMARY KEY(seats,position,profile,hand,prior)) WITHOUT ROWID""")
        db.executemany("INSERT INTO exchange VALUES (?,?,?,?,?,?,?,?,?)", samples)
        db.commit()
        require(
            db.execute("PRAGMA integrity_check").fetchone() == ("ok",),
            "Sidecar integrity",
        )
        parts = {}
        for n, pos, profile, hand, h, draws, payload, joint, comparison in db.execute(
            "SELECT * FROM exchange"
        ):
            bucket = parts.setdefault(f"{n}-{pos}-{profile}-B", {})
            bucket[f"{hand}:{h}"] = [
                draws,
                json.loads(payload) if payload else None,
                json.loads(joint) if joint else None,
                json.loads(comparison),
            ]
    artifact = {
        "schema": "exchange02",
        "frozen": signature,
        "mode": "B",
        "actions": ACTIONS["B"],
        "events": EVENTS,
        "fields": ["draws", "sample", "joint", "comparison"],
        "parts": parts,
    }
    (out / "browser_overlay.json").write_text(encode(artifact), encoding="utf8")


def write_review(
    out: Path, rows: list, samples: list, data: dict, frozen: dict, complete: str
) -> dict:
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with (out / "comparisons.csv").open("x", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fields)
        writer.writeheader()
        writer.writerows(rows)
    sidecar(out, samples, digest(frozen))
    report = dict(
        summary(rows, data),
        inputs=data["sources"],
        family=frozen["family"],
        campaign=frozen["campaign"],
        frozen=digest(frozen),
        completion=complete,
        files={p.name: checksum(p) for p in out.iterdir()},
    )
    (out / "review.json").write_text(
        json.dumps(report, indent=2, allow_nan=False), encoding="utf8"
    )
    return report


def main() -> None:
    for path in (BASE.parent, BASE, TARGET, REPORT):
        rc.safe_path(path)
    require((TARGET / "complete.json").is_file(), "Production refinement is incomplete")
    with rc.exclusive(BASE / ".campaign.lock"):
        require(not REPORT.exists(), f"Refusing to overwrite {REPORT}")
        rc.check_space(BASE, 4)
        spec = load_plan()
        contexts = contexts_for(spec["items"])
        frozen = verified(TARGET, spec, contexts)
        data = cohort()
        results, samples = collect(TARGET, spec, contexts, frozen, data)
        out = Path(mkdtemp(prefix="exchange02_review_staging_", dir=BASE))
        report = write_review(
            out, results, samples, data, frozen, checksum(TARGET / "complete.json")
        )
        out.rename(REPORT)
        print(REPORT, json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
