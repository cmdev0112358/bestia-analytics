"""Mergeable integer sufficient statistics. Payoffs are stored in thirds."""

from collections import Counter
from itertools import combinations
from math import sqrt

from bestia.policies import PASSING

MIN_SAMPLE = 100
SCREEN_MULTIPLIER = 1.96


def empty() -> dict:
    return {"n": 0, "actions": {}, "pairs": {}}


def record(group: dict, outcomes: dict) -> None:
    group["n"] += 1
    for name, (_, events) in outcomes.items():
        group["actions"].setdefault(name, Counter()).update(events)
    for left, right in combinations(outcomes, 2):
        delta = outcomes[left][0] - outcomes[right][0]
        pair = group["pairs"].setdefault(left + "|" + right, [0, 0])
        pair[0] += delta
        pair[1] += delta * delta


def merge(groups: list[dict]) -> dict:
    total = empty()
    for g in groups:
        accumulate(total, g)
    return total


def accumulate(total: dict, g: dict) -> None:
    total["n"] += g["n"]
    for name, events in g["actions"].items():
        total["actions"].setdefault(name, Counter()).update(events)
    for key, (s, ss) in g["pairs"].items():
        acc = total["pairs"].setdefault(key, [0, 0])
        acc[0] += s
        acc[1] += ss


# Each stratum contributes (population mass, total draws, eligible draws, sum, sum of squares).
Moments = tuple[float, int, int, float, float]


def ratio(rows: list[Moments]) -> tuple[float | None, float | None]:
    mass = sum(w * k / n for w, n, k, _, _ in rows)
    if not mass:
        return None, None
    mean = sum(w * s / n for w, n, _, s, _ in rows) / mass
    if sum(k for _, _, k, _, _ in rows) < 2:
        return mean, None
    if len(rows) == 1:
        _, _, k, s, ss = rows[0]
        return mean, sqrt(max(0, ss - s * s / k) / (k * (k - 1)))
    variance = 0.0
    for w, n, k, s, ss in rows:
        if n < 2:
            return mean, None
        if k:
            # Center eligible observations first to avoid subtracting large near-equals.
            within = max(0, ss - s * s / k)
            between = k * (n - k) / n * (s / k - mean) ** 2
            variance += w * w * (within + between) / (n * (n - 1))
    return mean, sqrt(variance) / mass


def moments(events: Counter, n: int) -> dict:
    a, b, c, d = [events[f"t{i}"] for i in range(4)]
    active = a + b + c + d
    tricks = b + 2 * c + 3 * d
    squares = b + 4 * c + 9 * d
    pay = (tricks - 3 * a, squares + 9 * a)
    return {
        "q": (n, active, active),
        "risk": (n, a, a),
        "tricks": (n, tricks, squares),
        "ev": (n, *pay),
        "active_ev": (active, *pay),
        "active_risk": (active, a, a),
        "active_tricks": (active, tricks, squares),
        **{f"p{i}": (active, v, v) for i, v in enumerate((a, b, c, d))},
    }


def summarize(strata: list[tuple[int, int, dict]]) -> dict:
    """Physical class size, full draw count and the observed history subset per class."""
    if not strata or any(
        w <= 0 or n <= 0 or not 0 <= g["n"] <= n for w, n, g in strata
    ):
        raise ValueError("Invalid stratum counts")
    raw = merge([g for _, _, g in strata])
    for _, _, group in strata:
        if group["n"] and any(
            group[field].keys() != raw[field].keys() for field in ("actions", "pairs")
        ):
            raise ValueError("Inconsistent policies across strata")
    size = raw["n"]
    population = sum(w for w, _, _ in strata)
    mass = sum(w * g["n"] / n for w, n, g in strata)
    effective = (
        mass**2 / sum((w / n) ** 2 * g["n"] for w, n, g in strata) if size else 0
    )
    actions, pairs = {}, {}
    for name, counts in raw["actions"].items():
        rows = [
            (w, n, moments(Counter(g["actions"].get(name, {})), g["n"]))
            for w, n, g in strata
        ]
        active = sum(counts[f"t{i}"] for i in range(4))
        active_mass = sum(w * data["q"][1] / n for w, n, data in rows)
        active_sq = sum((w / n) ** 2 * data["q"][1] for w, n, data in rows)
        m = {
            "active": active,
            "active_effective": round(active_mass**2 / active_sq, 8) if active else 0,
            "nonparticipating": size - active,
            "canceled": counts["no_declarer"] + counts["lone_declarer_withdraws"],
            "events": dict(counts),
            "changed_rate": sum(
                w * g["actions"].get(name, {}).get("changed", 0) / n
                for w, n, g in strata
            )
            / mass,
        }
        for metric in rows[0][2]:
            value, se = ratio([(w, n, *data[metric]) for w, n, data in rows])
            scale = 3 if metric.endswith("ev") else 1
            m[metric] = None if value is None else value / scale
            m[metric + "_se"] = None if se is None else se / scale
        if abs(m["ev"] - (m["tricks"] / 3 - m["risk"])) > 1e-10:
            raise ArithmeticError("EV identity")
        if active and abs(m["ev"] - m["q"] * m["active_ev"]) > 1e-10:
            raise ArithmeticError("Conditional EV identity")
        actions[name] = m
    for key in raw["pairs"]:
        value, se = ratio(
            [(w, n, g["n"], *g["pairs"].get(key, [0, 0])) for w, n, g in strata]
        )
        left, right = key.split("|")
        if abs(value / 3 - actions[left]["ev"] + actions[right]["ev"]) > 1e-10:
            raise ArithmeticError("Pair mismatch")
        pairs[key] = [value / 3, None if se is None else se / 3]
    return {
        "n": size,
        "draws": sum(n for _, n, _ in strata),
        "frequency": mass / population,
        "effective": round(effective, 8),
        "population": population,
        "actions": actions,
        "pairs": pairs,
        "equal_pairs": [
            key for key, (_, squares) in raw["pairs"].items() if squares == 0
        ],
    }


def gap(summary: dict, left: str, right: str) -> tuple[float, float | None]:
    pairs = summary["pairs"]
    if left + "|" + right in pairs:
        return tuple(pairs[left + "|" + right])
    value, se = pairs[right + "|" + left]
    return -value, se


def choose(summary: dict) -> dict:
    # Exclude diagnostic play variants from entry optimization.
    names = [name for name in summary["actions"] if "/" not in name]

    def best(options: list[str]) -> str:
        return max(options, key=lambda x: summary["actions"][x]["ev"])

    return {
        "winner": best(names),
        "declare": best([x for x in names if x not in PASSING]),
        "pass": best(list(PASSING)),
    }


def uncertain(summary: dict, choice: dict) -> bool:
    value, se = gap(summary, choice["declare"], choice["pass"])
    return (
        summary["effective"] < MIN_SAMPLE
        or not se
        or abs(value) <= SCREEN_MULTIPLIER * se
    )


def assess(summary: dict, choice: dict) -> dict:
    """Screen the frozen winner against the opposite family and same-side alternatives."""
    winner = choice["winner"]

    def family(name: str) -> str:
        return "pass" if name in PASSING else "declare"

    def screen(same: bool) -> str:
        rivals = [
            x
            for x in summary["actions"]
            if x != winner and "/" not in x and (family(x) == family(winner)) == same
        ]
        for rival in rivals:
            value, se = gap(summary, winner, rival)
            if (
                summary["effective"] < MIN_SAMPLE
                or not se
                or value <= SCREEN_MULTIPLIER * se
            ):
                return "inconclusive"
        return "validated screen"

    return {
        **choice,
        "side": family(winner),
        "entry": screen(False),
        "within": screen(True),
    }
