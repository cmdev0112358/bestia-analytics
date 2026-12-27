"""Verify the completed production refinement and publish a separate comparison."""

import csv
import json
from collections import Counter
from pathlib import Path
from tempfile import mkdtemp

import run_campaign as rc
from audit.analyze import CELLS, GOOD, KEYS
from audit.verify import inspect_data
from bestia.sampling import digest, encode
from bestia.study_output import checksum
from bestia.study_runner import summaries

from .evidence import action_metrics, decision, exchange_metrics, side
from .launch import freeze, original_choices, specification, verify_stage
from .selection import (
    BASE,
    SIZE,
    TARGET,
    TRAIN,
    VALIDATION,
    contexts_for,
    histories,
    key_for,
    load_plan,
    require,
    rows,
)

REPORT = BASE / "refinement_01_review"


def checked(path: Path) -> dict:
    rc.safe_path(path)
    return json.loads(path.read_bytes())


def load_completed(plan: dict) -> tuple:
    spec = specification(plan, False)
    require(
        checked(TARGET / "campaign.json") == spec, "Not the sealed production design"
    )
    frozen = checked(TARGET / "frozen.json")
    signature = digest(spec)
    require(frozen["campaign"] == signature, "Wrong training signature")
    require(
        frozen["training"] == verify_stage(TARGET, "train", TRAIN, SIZE, signature),
        "Training changed",
    )
    validation = verify_stage(TARGET, "validation", VALIDATION, SIZE, digest(frozen))
    total = SIZE * (TRAIN + VALIDATION)
    require(
        checked(TARGET / "complete.json")
        == {
            "campaign": signature,
            "frozen": digest(frozen),
            "validation": validation,
            "draws": total,
            "rounds": 9 * total,
        },
        "Invalid completion marker",
    )
    contexts = contexts_for(plan["contexts"])
    original = original_choices(contexts)
    choices = frozen["choices"]
    require(len(choices) == len(original), "Missing decisions")
    # Fixed after training. Count every proposed change, even if a history never reappears.
    family = max(
        1, sum(r["original"] != r["trained"]["winner"] for r in choices.values())
    )
    return contexts, original, frozen, family


def export(path: Path, records: list, fields: list | None = None) -> None:
    with path.open("x", encoding="utf8", newline="") as stream:
        writer = csv.DictWriter(stream, fields or list(records[0]))
        writer.writeheader()
        writer.writerows(records)


def compare_selected(
    out: Path, contexts: list, old: dict, frozen: dict, family: int
) -> tuple:
    actions, pairs, exchanges, changes = [], [], [], []
    overlay = {}
    counts = Counter()
    signature = digest(frozen)
    for i, c in enumerate(contexts):
        job = rc.Job(c.table, c.position, c.profile)
        training = rc.recover(TARGET / f"train-{i:03}.z", frozen["campaign"], TRAIN)
        inspect_data(training, job, "train", TRAIN, counts)
        expected = freeze([c], {0: [training]}, old)
        validation = rc.recover(TARGET / f"validation-{i:03}.z", signature, VALIDATION)
        inspect_data(validation, job, "validation", VALIDATION, counts)
        lookup = {(key[2], key[4]): s for key, s in summaries([c], {0: [validation]})}
        for mode, h in histories(c):
            key = key_for(c, mode, h)
            ids = dict(zip(KEYS, key, strict=True))
            choice = frozen["choices"][encode(key)]
            require(choice == expected[encode(key)], key)
            s = lookup.get((mode, h))
            result = decision(job, c.key.label, mode, h, choice, s, family)
            change = {
                **ids,
                "scope": "all" if h == "all" else "conditional",
                "original_entry_level": old[key]["entry_level"],
                "original_historical_ev": old[key]["ev"],
                "original_train_n": old[key]["train_n"],
                "original_validation_n": old[key]["validation_n"],
                **result,
            }
            changes.append(change)
            overlay[key] = (result, s["actions"][result["action"]] if s else None)
            if not s:
                continue
            common = {
                **ids,
                "validation_n": s["n"],
                "frequency": s["frequency"],
                "population": s["population"],
            }
            for name, v in s["actions"].items():
                actions.append({**common, "action": name, **action_metrics(v, s["n"])})
            for name, (delta, se) in s["pairs"].items():
                left, right = name.split("|")
                pairs.append(
                    {
                        **common,
                        "left": left,
                        "right": right,
                        "difference": delta,
                        "se": se,
                        "equal_sample_payoffs": name in s["equal_pairs"],
                    }
                )
            if mode == "B":
                exchanges.append({**common, **exchange_metrics(s)})
    require(len(changes) == len(overlay) == len(old), "Incomplete review")
    export(out / "comparisons.csv", changes)
    export(
        out / "remaining_uncertain.csv",
        [r for r in changes if r["needs_review"]],
        list(changes[0]),
    )
    export(out / "validation_actions.csv", actions)
    export(out / "validation_pairs.csv", pairs)
    export(out / "exchange_comparisons.csv", exchanges)
    return overlay, changes, counts


def dashboard_row(row: dict, match: tuple | None) -> dict:
    result, v = match if match else (None, None)
    adopted = bool(result and result["accepted"])
    original = "final_campaign_02"
    fresh = "refinement_01"
    metrics = v or row
    n = result["validation_n"] if v else int(row["validation_n"])
    frequency = result["validation_n"] / VALIDATION if result else n / 2500
    name = result["action"] if result else row["action"]
    return {
        **{k: row[k] for k in KEYS},
        "population": row["population"],
        "action": name,
        "entry": side(name),
        "original_action": row["action"],
        "recommendation_source": fresh if adopted else original,
        "metrics_source": fresh if v else original,
        "status": result["status"] if result else "not_selected",
        "needs_review": result["needs_review"] if result else row["level"] not in GOOD,
        "level": result["level"] if v else row["level"],
        "entry_level": result["entry_level"] if v else row["entry_level"],
        "train_n": result["train_n"] if adopted else row["train_n"],
        "training_fallback": False if adopted else row["fallback"],
        "validation_n": n,
        "effective": n,
        "draws": VALIDATION if v else 2500,
        "frequency": frequency,
        "mass": int(row["population"]) / 365560 * frequency,
        "metrics_frequency": n / (VALIDATION if v else 2500),
        **{
            k: metrics[k]
            for k in (
                "ev",
                "ev_se",
                "risk",
                "risk_se",
                "tricks",
                "tricks_se",
                "q",
                "active",
                "active_risk",
            )
        },
        "success": round((float(metrics["q"]) - float(metrics["risk"])) * n) / n
        if n
        else None,
    }


def dashboard(out: Path, overlay: dict) -> None:
    writer = None
    count = 0
    with (out / "recommendations.csv").open("x", encoding="utf8", newline="") as stream:
        for row in rows("decision_reliability"):
            key = tuple(row[k] for k in KEYS)
            data = dashboard_row(row, overlay.pop(key, None))
            if writer is None:
                writer = csv.DictWriter(stream, list(data))
                writer.writeheader()
            writer.writerow(data)
            count += 1
    require(count == CELLS and not overlay, "Dashboard coverage mismatch")


def stats(changes: list) -> dict:
    groups = {}
    for scope in ("all", "conditional"):
        items = [r for r in changes if r["scope"] == scope]
        groups[scope] = {
            "cells": len(items),
            "accepted": sum(r["accepted"] for r in items),
            "entry_changes": sum(r["entry_change"] != "unchanged" for r in items),
            "exchange_changes": sum(r["exchange_switch"] for r in items),
            "redeal_changes": sum(r["redeal_switch"] for r in items),
            "remaining_uncertain": sum(r["needs_review"] for r in items),
            "fresh_validation_observed": sum(r["validation_n"] > 0 for r in items),
            **{
                k: Counter(r[k] for r in items)
                for k in (
                    "status",
                    "original_level",
                    "original_on_fresh_level",
                    "trained_level",
                    "level",
                    "proposal",
                    "change",
                )
            },
        }
    return groups


def main() -> None:
    for path in (BASE.parent, BASE, TARGET, REPORT):
        rc.safe_path(path)
    require((TARGET / "complete.json").is_file(), "Production refinement is incomplete")
    with rc.exclusive(BASE / ".campaign.lock"):
        require(not REPORT.exists(), f"Refusing to overwrite {REPORT}")
        rc.check_space(BASE, 4)
        plan = load_plan()
        contexts, old, frozen, family = load_completed(plan)
        out = Path(mkdtemp(prefix="review_staging_", dir=BASE))
        overlay, changes, counts = compare_selected(out, contexts, old, frozen, family)
        dashboard(out, overlay)
        report = {
            "schema": 1,
            "selection": digest(plan),
            "frozen": digest(frozen),
            "completion": checksum(TARGET / "complete.json"),
            "analysis_sources": {
                name: checksum(Path(__file__).with_name(name))
                for name in ("compare.py", "evidence.py")
            },
            "family_size": family,
            "original": "final_campaign_02",
            "fresh": "refinement_01",
            "design": plan["design"],
            "counts": counts,
            "results": stats(changes),
            "files": {f.name: checksum(f) for f in out.iterdir()},
        }
        (out / "review.json").write_text(
            json.dumps(report, indent=2, allow_nan=False), encoding="utf8"
        )
        out.rename(REPORT)
        print(f"Verified {len(changes)} comparisons. Review saved in {REPORT}")


if __name__ == "__main__":
    main()
