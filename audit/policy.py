"""Recombine mutually exclusive histories to evaluate frozen class policies."""

from math import sqrt

from bestia.estimates import gap

from .verify import TOTAL, Job, check


def moments(mean: float, se: float | None, n: int) -> tuple[int, int]:
    """Recover exact integer totals in thirds from a single-class summary."""
    first = 3 * n * mean
    second = 9 * n * (mean**2 + (n - 1) * (se or 0) ** 2)
    check(
        abs(first - round(first)) < 1e-6 and abs(second - round(second)) < 1e-6,
        "integer reconstruction",
    )
    return round(first), round(second)


def evaluate(job: Job, mode: str, weights: dict, validation: dict) -> dict:
    means = [0.0] * 3
    variances = [0.0] * 3
    for hand, weight in weights.items():
        n, base, metrics, _ = validation[mode, hand, "all"]
        baseline = base["winner"]
        fixed = metrics[baseline]
        totals = [list(moments(fixed["ev"], fixed["ev_se"], n)), [0, 0], [0, 0]]
        seen = 0
        for prior in range(job.position):
            key = (mode, hand, str(prior))
            if key not in validation:
                continue
            k, choice, actions, pairs = validation[key]
            seen += k
            a = choice["winner"]
            row = actions[a]
            d, se = gap({"pairs": pairs}, a, baseline) if a != baseline else (0, 0)
            for i, (mu, error) in enumerate(((row["ev"], row["ev_se"]), (d, se)), 1):
                s, q = moments(mu, error, k)
                totals[i][0] += s
                totals[i][1] += q
        check(
            seen == n and totals[1][0] - totals[0][0] == totals[2][0],
            "policy difference",
        )
        for i, (s, q) in enumerate(totals):
            means[i] += weight / TOTAL * s / (3 * n)
            variances[i] += (
                (weight / TOTAL) ** 2 * (n * q - s * s) / (9 * n * n * (n - 1))
            )
    row = {
        "table": job.table,
        "position": job.position,
        "profile": job.profile,
        "mode": mode,
    }
    for i, name in enumerate(("all_ev", "conditional_ev", "difference")):
        row[name] = means[i]
        row[name + "_se"] = sqrt(variances[i])
    return row
