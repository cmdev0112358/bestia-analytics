"""Separate evidence against a plan from unresolved uncertainty around it."""

import csv
import json
from collections import Counter, defaultdict

from .analyze import GOOD, KEYS, MATERIAL, save_csv
from .verify import OUT


def main() -> None:
    priority = {}
    counts = Counter()
    tables = defaultdict(Counter)
    examples = {}
    with (OUT / "decision_reliability.csv").open(newline="", encoding="utf8") as file:
        for row in csv.DictReader(file):
            if row["prior"] == "all":
                tables[row["hand"]][row["table"]] += float(row["ev"]) / (
                    8 * int(row["table"])
                )
                if row["action"] in ("redeal", "few"):
                    counts["all_positive_redraw"] += float(row["ev"]) > 0
                scope = "all"
            else:
                scope = "conditional"
            if not row["regret_upper"]:
                continue
            if float(row["regret_lower"]) > 0:
                counts[scope + "_opposed"] += 1
                counts[scope + "_opposed_mass"] += float(row["mass"]) / 360
            if float(row["regret_lower"]) > MATERIAL:
                counts[scope + "_material_opposed"] += 1
            if row["level"] in GOOD or float(row["margin"]) < 0:
                continue
            if float(row["regret_upper"]) <= MATERIAL:
                continue
            key = tuple(row[k] for k in ("table", "position", "profile", "hand"))
            score = float(row["mass"]) * (float(row["regret_upper"]) - MATERIAL)
            if key not in priority or priority[key]["priority"] < score:
                priority[key] = {
                    k: row[k]
                    for k in KEYS
                    + [
                        "action",
                        "challenger",
                        "level",
                        "entry_level",
                        "train_n",
                        "validation_n",
                        "mass",
                        "margin",
                        "margin_se",
                        "regret_upper",
                    ]
                }
                priority[key]["priority"] = score
    ordered = sorted(priority.values(), key=lambda x: -x["priority"])
    save_csv("uncertainty_candidates.csv", ordered)
    ranges = {hand: max(c.values()) - min(c.values()) for hand, c in tables.items()}
    for hand in sorted(ranges, key=ranges.get, reverse=True)[:5]:
        examples[hand] = tables[hand]
    result = {
        "uncertainty_targets": len(ordered),
        "counts": counts,
        "largest_table_ranges": examples,
    }
    (OUT / "sensitivity.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print(result, ordered[0])


if __name__ == "__main__":
    main()
