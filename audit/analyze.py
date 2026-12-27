"""Classify frozen policies and describe their independent validation performance."""

import csv
import json
import math
import zlib
from collections import Counter, defaultdict
from statistics import NormalDist

from bestia.estimates import gap
from bestia.sampling import digest

from .policy import evaluate
from .verify import CACHE, JOBS, OUT, PASS, TOTAL, check

HIGH = "HIGH CONFIDENCE"
MOD = "MODERATE CONFIDENCE"
LOW = "LOW CONFIDENCE"
INC = "STATISTICALLY INCONCLUSIVE"
MISS = "INSUFFICIENT INFORMATION"
LEVELS = (HIGH, MOD, LOW, INC, MISS)
GOOD = (HIGH, MOD)
MATERIAL = 0.01
CELLS = 205800
Z = {k: NormalDist().inv_cdf(1 - 0.025 / k) for k in range(1, 5)}
KEYS = ["table", "position", "profile", "mode", "hand", "prior"]


def canonical(name: str, hand: str, prior: str, remaining: int) -> str:
    """Only collapse rules that coincide on every deal within this cell."""
    if prior != "all":
        previous = int(prior)
        if previous + remaining == 0 and name in PASS:
            return "fold"
        if name == "few":
            if previous >= 3:
                return "fold"
            if previous + remaining <= 2:
                return "redeal"
    if name == "H3":
        t, _, _, a, b = hand.split("_")
        if int(t[1:]) + int(a[4:]) + int(b[3:]) == 3:
            return "keep"
    return name


def radius(se: float, span: float, n: int, k: int, cells: int = 1) -> float:
    # Empirical Bernstein bound, two tails and Bonferroni over frozen contrasts.
    log = math.log(4 * k * cells / 0.05)
    return math.sqrt(2 * log) * se + 7 * span * log / (3 * (n - 1))


def grade(contrasts: list, n: int) -> tuple:
    if n < 100:
        return MISS, None, None, False
    k = len(contrasts)
    robust = adjusted = nominal = global_ok = True
    worst = loss = 0.0
    for d, se, span in contrasts:
        half = radius(se, span, n, k)
        robust &= d > half
        global_ok &= d > radius(se, span, n, k, CELLS)
        # Sum of squares divided by maximum squared contrast bounds nonzero pairs.
        support = n * ((n - 1) * se**2 + d * d) / (span / 2) ** 2
        adjusted &= se > 0 and d > Z[k] * se and support >= 10 - 1e-10
        nominal &= se > 0 and d > 1.96 * se
        worst = max(worst, min(span / 2, half - d))
        loss = max(loss, d * -1 - half)
    level = HIGH if robust else MOD if adjusted else LOW if nominal else INC
    return level, worst, loss, global_ok


def classify(
    job: object, hand: str, h: str, n: int, choice: dict, m: dict, pairs: dict
) -> dict:
    winner = choice["winner"]

    def alias(a: str) -> str:
        return canonical(a, hand, h, job.table - job.position)

    same = [a for a in m if a != winner and alias(a) == alias(winner)]
    distinct = {}
    for a in m:
        if a in same:
            check(
                gap({"pairs": pairs}, winner, a)[0] == 0
                and gap({"pairs": pairs}, winner, a)[1] in (0, None),
                "alias",
            )
        elif a != winner:
            distinct.setdefault(alias(a), a)
    ordered = sorted(m, key=lambda a: -m[a]["ev"])
    best, second = ordered[:2]

    def delta(a: str, b: str) -> tuple:
        return gap({"pairs": pairs}, a, b)

    top, se = delta(best, second)
    rival = max(distinct.values(), key=lambda a: m[a]["ev"])
    margin, err = delta(winner, rival)
    contrasts = []
    opposite = []
    for a in distinct.values():
        span = 2 if "fold" in (alias(winner), alias(a)) else 4
        item = (*delta(winner, a), span)
        contrasts.append(item)
        if (a in PASS) != (winner in PASS):
            opposite.append(item)
    level, upper, lower, global_ok = grade(contrasts, n)
    entry, entry_upper, _, _ = grade(opposite, n)
    return {
        "validation_best": best,
        "runner_up": second,
        "top_gap": top,
        "top_gap_se": se,
        "equivalent": "|".join(same),
        "challenger": rival,
        "margin": margin,
        "margin_se": err,
        "level": level,
        "entry_level": entry,
        "regret_upper": upper,
        "regret_lower": lower,
        "entry_regret_upper": entry_upper,
        "global_bound_pass": global_ok,
        "observed_regret": max(0, -margin),
        "in_best_set": margin >= -1e-12,
        "entry_margin": min(v[0] for v in opposite),
        "zero_pair_se": any(v[1] == 0 for v in contrasts),
    }


def wilson(p: float, n: int) -> tuple:
    z = 1.959963984540054
    center = (p + z * z / (2 * n)) / (1 + z * z / n)
    half = (
        z * math.sqrt(max(0, p * (1 - p) / n) + z * z / (4 * n * n)) / (1 + z * z / n)
    )
    return max(0, center - half), min(1, center + half)


def decision(
    job: object, mode: str, hand: str, h: str, train: dict, val: dict, w: int
) -> dict:
    key = (mode, hand, h)
    tr = train.get(key)
    base = tr or train[mode, hand, "all"]
    winner = base[1]["winner"]
    row = {
        "table": job.table,
        "position": job.position,
        "profile": job.profile,
        "mode": mode,
        "hand": hand,
        "prior": h,
        "population": w,
        "train_n": tr[0] if tr else 0,
        "action": winner,
        "fallback": not tr,
        "train_ev": tr[2][winner]["ev"] if tr else None,
        "train_se": tr[2][winner]["ev_se"] if tr else None,
    }
    if key not in val:
        return dict(**row, validation_n=0, mass=0, level=MISS, entry_level=MISS)
    n, choice, metrics, pairs = val[key]
    check(choice["winner"] == winner and choice["fallback"] == bool(not tr), "freeze")
    v = metrics[winner]
    row.update(
        validation_n=n,
        mass=w / TOTAL * n / 2500,
        **{k: x for k, x in v.items() if k != "exchange"},
        **classify(job, hand, h, n, choice, metrics, pairs),
    )
    row.update(
        screen_entry=choice["entry"],
        screen_within=choice["within"],
        risk_low=wilson(v["risk"], n)[0],
        risk_high=wilson(v["risk"], n)[1],
    )
    for key in ("ev", "tricks"):
        se = v[key + "_se"]
        if se:
            row[key + "_low"] = v[key] - 1.96 * se
            row[key + "_high"] = v[key] + 1.96 * se
    return row


def add(c: Counter, row: dict, metrics: dict, weight: float) -> None:
    c["total"] += weight
    c[row["level"]] += weight
    c["entry_" + row["entry_level"]] += weight
    c["action_" + row["action"]] += weight
    if row["validation_n"] == 0:
        c["unseen"] += weight
        return
    c["observed"] += weight
    for k in (
        "ev",
        "risk",
        "tricks",
        "q",
        "observed_regret",
        "in_best_set",
        "zero_pair_se",
        "global_bound_pass",
        "fallback",
    ):
        c[k] += row[k] * weight
    for k in ("ev", "risk", "tricks"):
        c["keep_" + k] += metrics["keep"][k] * weight
    for k in ("few", "redeal", "H3"):
        if k in metrics:
            c[k + "_ev"] += metrics[k]["ev"] * weight
            c[k + "_q"] += metrics[k]["q"] * weight
    for key, yes in {
        "entry_supported": row["entry_level"] in GOOD,
        "supported": row["level"] in GOOD,
        "entry_reversed": row["entry_margin"] < -1e-12,
        "material_reversal": row["observed_regret"] > MATERIAL + 1e-12,
        "material_lower_bound": (row["regret_lower"] or 0) > MATERIAL,
        "small_upper_bound": row["regret_upper"] is not None
        and row["regret_upper"] <= MATERIAL,
        "same_policy_alias": bool(row["equivalent"]),
        "top_tie": abs(row["top_gap"]) < 1e-12,
        "top_close": row["top_gap"] <= MATERIAL + 1e-12,
        "screen_entry_pass": row["screen_entry"] == "validated screen",
        "screen_both_pass": row["screen_entry"]
        == row["screen_within"]
        == "validated screen",
        "sparse_training": row["train_n"] < 100,
        "sparse_validation": row["validation_n"] < 100,
        "active_under_100": 0 < row["active"] < 100,
        "supported_pass": row["action"] in PASS and row["entry_level"] in GOOD,
        "supported_fold": row["action"] == "fold" and row["level"] in GOOD,
        "supported_redraw": row["action"] in ("few", "redeal") and row["level"] in GOOD,
    }.items():
        c[key] += weight * yes
    if row["train_n"]:
        c["matched"] += weight
        c["train_ev"] += weight * row["train_ev"]
        c["optimism"] += weight * (row["train_ev"] - row["ev"])
    if "H3" in metrics:
        c["B"] += weight
        for i, k in enumerate(metrics["H3"]["exchange"]):
            c[f"exchange_{i}"] += weight * k / row["validation_n"]


def quantiles(values: list) -> list:
    ordered = sorted(values)
    return [
        ordered[round((len(values) - 1) * p)]
        for p in (0, 0.05, 0.25, 0.5, 0.75, 0.95, 1)
    ]


def rates(c: Counter) -> dict:
    return {k: round(v / c["total"], 9) for k, v in c.items() if k != "total"}


def save_csv(name: str, rows: list) -> None:
    with (OUT / name).open("w", encoding="utf8", newline="") as file:
        writer = csv.DictWriter(file, list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def analyze() -> None:
    audit = json.loads((OUT / "integrity.json").read_text())
    weights = audit["weights"]
    groups = defaultdict(Counter)
    weighted = defaultdict(Counter)
    distributions = defaultdict(list)
    targets = []
    policies = []
    extremes = defaultdict(list)
    profile_range = defaultdict(list)
    switches = Counter()
    repeated = {}
    accounting = Counter()
    scope_names = ("all", "conditional")
    with (OUT / "decision_reliability.csv").open(
        "w", encoding="utf8", newline=""
    ) as file:
        writer = None
        for job in JOBS:
            records = json.loads(
                zlib.decompress((CACHE / (job.name + ".bin")).read_bytes())
            )
            check(digest(records) == audit["cache_hashes"][job.name], job.name)
            train, val = {}, {}
            for stage, mode, hand, h, w, n, choice, metrics, pairs in records:
                check(weights[hand] == w, hand)
                (train if stage == "train" else val)[mode, hand, h] = (
                    n,
                    choice,
                    metrics,
                    pairs,
                )
            policies.extend(evaluate(job, mode, weights, val) for mode in "AB")
            if job.profile == "usual":
                repeated = {}
            for hand, w in weights.items():
                priority = []
                for mode in "AB":
                    for h in ["all", *map(str, range(job.position))]:
                        row = decision(job, mode, hand, h, train, val, w)
                        if writer is None:
                            columns = list(row)
                            for k in ("ev_low", "ev_high", "tricks_low", "tricks_high"):
                                if k not in columns:
                                    columns.append(k)
                            writer = csv.DictWriter(file, columns)
                            writer.writeheader()
                        writer.writerow(row)
                        scope = scope_names[int(h != "all")]
                        n = row["validation_n"]
                        metrics = val[mode, hand, h][2] if n else {}
                        if h != "all":
                            accounting[
                                f"train_{bool(row['train_n'])}_validation_{bool(n)}"
                            ] += 1
                        for dim, label in [
                            ("overall", "all"),
                            ("table", job.table),
                            ("position", job.position),
                            ("seat_in_table", f"{job.table}/{job.position}"),
                            ("hand", hand),
                            ("mode", mode),
                            ("profile", job.profile),
                            ("action", row["action"]),
                            ("prior", h),
                        ]:
                            group = (scope, dim, str(label))
                            add(groups[group], row, metrics, 1)
                            add(weighted[group], row, metrics, row["mass"])
                        if not n:
                            continue
                        for k in (
                            "validation_n",
                            "train_n",
                            "ev_se",
                            "risk_se",
                            "tricks_se",
                            "margin",
                            "margin_se",
                            "top_gap",
                            "top_gap_se",
                            "observed_regret",
                            "regret_upper",
                            "train_se",
                        ):
                            if row.get(k) is not None:
                                distributions[scope + "_" + k].append(row[k])
                        if h == "all":
                            for v in metrics.values():
                                for k in ("ev_se", "risk_se", "tricks_se"):
                                    if v["q"] > 0:
                                        distributions[
                                            "participating_plans_" + k
                                        ].append(v[k])
                            repeated.setdefault((mode, hand), []).append(
                                (row["ev"], row["action"], row["action"] in PASS)
                            )
                            if job.profile == "mixed_high":
                                vals, actions, sides = zip(*repeated[mode, hand])
                                profile_range[hand].append(max(vals) - min(vals))
                                switches["profile_action"] += len(set(actions)) > 1
                                switches["profile_side"] += len(set(sides)) > 1
                                switches["profile_cells"] += 1
                            if mode == "B":
                                other = train["A", hand, h][1]["winner"]
                                switches["mode_cells"] += 1
                                switches["mode_side"] += (row["action"] in PASS) != (
                                    other in PASS
                                )
                        if h == "all" or n >= 100:
                            example = {
                                k: row[k]
                                for k in KEYS
                                + [
                                    "action",
                                    "ev",
                                    "ev_se",
                                    "margin",
                                    "margin_se",
                                    "level",
                                    "validation_n",
                                    "risk",
                                    "tricks",
                                    "q",
                                    "entry_level",
                                ]
                            }
                            for key, value in {
                                "best": row["ev"],
                                "worst": -row["ev"],
                                "reversal": row["observed_regret"],
                                "fold": row["margin"]
                                if row["action"] == "fold"
                                else -10,
                                "few": row["margin"]
                                if row["action"] == "few" and row["q"]
                                else -10,
                                "redeal": row["margin"]
                                if row["action"] == "redeal" and row["q"]
                                else -10,
                                "H3": row["margin"] if row["action"] == "H3" else -10,
                            }.items():
                                if value <= -10:
                                    continue
                                bucket = extremes[scope + "_" + key]
                                if value > -10 and (not bucket or value > bucket[0]):
                                    extremes[scope + "_" + key] = [value, example]
                        if row["level"] not in GOOD:
                            # Exploratory ranking, not a significance test or an expected gain.
                            score = row["mass"] * max(
                                0, row["observed_regret"] - MATERIAL
                            )
                            if score > 1e-14:
                                priority.append(
                                    dict(
                                        **{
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
                                                "regret_lower",
                                                "regret_upper",
                                            ]
                                        },
                                        priority=score,
                                        reason="retrain_then_validate"
                                        if row["train_n"] < 100 or row["regret_lower"]
                                        else "check_frozen_choice",
                                    )
                                )
                if priority:
                    selected = max(priority, key=lambda x: x["priority"])
                    selected["flagged_cells"] = len(priority)
                    targets.append(selected)
    save_csv("policy_comparison.csv", policies)
    targets.sort(key=lambda t: -t["priority"])
    save_csv("refinement_candidates.csv", targets)
    breakdown = []
    strategy = []
    for group, c in groups.items():
        scope, dim, label = group
        m = weighted[group]
        common = {"scope": scope, "dimension": dim, "value": label}
        for level in LEVELS:
            breakdown.append(
                dict(
                    **common,
                    level=level,
                    total=c["total"],
                    count=c[level],
                    percent=100 * c[level] / c["total"],
                    entry_count=c["entry_" + level],
                    entry_percent=100 * c["entry_" + level] / c["total"],
                    weighted_percent=100 * m[level] / m["total"]
                    if m["total"]
                    else None,
                    weighted_entry_percent=100 * m["entry_" + level] / m["total"]
                    if m["total"]
                    else None,
                )
            )
        strategy.append(
            dict(
                **common,
                observed=c["observed"],
                mass=m["total"] / 360,
                equal_ev=c["ev"] / c["observed"] if c["observed"] else None,
                **{
                    k: m[k] / m["total"] if m["total"] else None
                    for k in (
                        "ev",
                        "risk",
                        "tricks",
                        "q",
                        "keep_ev",
                        "keep_risk",
                        "keep_tricks",
                        "few_ev",
                        "redeal_ev",
                        "action_fold",
                        "action_few",
                        "action_redeal",
                        "action_keep",
                        "action_H3",
                        "supported",
                        "entry_supported",
                        "observed_regret",
                    )
                },
                **{
                    k: m[k] / m["B"] if m["B"] else None
                    for k in ("H3_ev", "exchange_0", "exchange_1", "exchange_2")
                },
            )
        )
    save_csv("reliability_by_group.csv", breakdown)
    save_csv("strategy_by_group.csv", strategy)
    scales = {}
    for scope, expected in zip(scope_names, (37800, 168000)):
        key = (scope, "overall", "all")
        c, m = groups[key], weighted[key]
        check(c["total"] == expected and abs(m["total"] - 360) < 1e-7, scope)
        scales[scope] = {"counts": c, "weighted": rates(m), "equal": rates(c)}
    ranges = {hand: sum(values) / len(values) for hand, values in profile_range.items()}
    cost = {}
    for top in (100, 500, len(targets), 18900):
        cost[top] = {
            str(n): round(top * n * 59771 / 51975000, 2)
            for n in (750, 2500, 7500, 10000, 11000)
        }
    report = {k: v for k, v in audit.items() if k != "cache_hashes"}
    report.update(
        numerical_boundaries=json.loads((OUT / "boundaries.json").read_bytes()),
        decision_cells=CELLS,
        class_allocations=len(JOBS) * len(weights),
        total_draws=audit["counts"]["train_draws"]
        + audit["counts"]["validation_draws"],
        total_rounds=audit["counts"]["train_rounds"]
        + audit["counts"]["validation_rounds"],
        policy_quantiles={
            name: quantiles([p[name] for p in policies])
            for name in (
                "all_ev_se",
                "conditional_ev_se",
                "difference",
                "difference_se",
            )
        },
        scopes=scales,
        conditional_coverage=accounting,
        switches=switches,
        quantile_levels=[0, 0.05, 0.25, 0.5, 0.75, 0.95, 1],
        quantiles={k: quantiles(v) for k, v in distributions.items()},
        extremes={k: v[1] for k, v in extremes.items()},
        mean_profile_ranges=ranges,
        targets=len(targets),
        material_threshold=MATERIAL,
        cost_seconds=cost,
    )
    (OUT / "audit_summary.json").write_text(
        json.dumps(report, indent=2, allow_nan=False), encoding="utf8"
    )
    print(accounting, switches, len(targets))


if __name__ == "__main__":
    analyze()
