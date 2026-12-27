"""Count literal floating point boundary effects without altering stored values."""

import csv
import json
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

from bestia.study_output import METRICS

from .verify import JOBS, OUT, ROOT, check


def scan(batch: str) -> tuple:
    counts = Counter()
    examples = {}
    maxima = Counter()
    for file in ("actions.csv", "pairs.csv"):
        with (ROOT / batch / file).open(encoding="utf8", newline="") as stream:
            rows = csv.reader(stream)
            fields = next(rows)
            names = (
                METRICS + ["changed_rate", "frequency"]
                if file == "actions.csv"
                else ["difference"]
            )
            limits = []
            for name in names:
                lo, hi = (
                    (-2, 2)
                    if name == "difference"
                    else (-1, 1)
                    if name.endswith("ev")
                    else (0, 3)
                    if name.endswith("tricks")
                    else (0, 1)
                )
                limits.append((fields.index(name), lo, hi))
            errors = [i for i, f in enumerate(fields) if f.endswith("_se") or f == "se"]
            for row in rows:
                counts[file] += 1
                for i, lo, hi in limits:
                    if row[i] and not lo <= float(row[i]) <= hi:
                        key = fields[i] + "_outside"
                        counts[key] += 1
                        maxima[key] = max(
                            maxima[key], lo - float(row[i]), float(row[i]) - hi
                        )
                        examples.setdefault(key, [batch, rows.line_num, row[i]])
                for i in errors:
                    if row[i] and 0 < float(row[i]) < 1e-12:
                        key = fields[i] + "_tiny"
                        counts[key] += 1
                        maxima[key] = max(maxima[key], float(row[i]))
                        counts["tiny_with_effective_at_least_100"] += (
                            float(row[14]) >= 100
                        )
                        examples.setdefault(key, [batch, rows.line_num, row[i]])
    return counts, examples, maxima


def main() -> None:
    total = Counter()
    samples = {}
    peak = Counter()
    with ProcessPoolExecutor(max_workers=4) as pool:
        for counts, examples, maxima in pool.map(scan, [j.name for j in JOBS]):
            peak |= maxima
            total.update(counts)
            samples.update(examples)
    audit = json.loads((OUT / "integrity.json").read_bytes())
    for name in ("action", "pair"):
        check(total[name + "s.csv"] == audit["counts"][name + "_rows"], name)
    report = {"counts": total, "examples": samples, "max_excess_or_tiny_se": peak}
    (OUT / "boundaries.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(report)


if __name__ == "__main__":
    main()
