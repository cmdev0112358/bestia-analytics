"""Pure comparisons between two preselected policies on one held-out sample."""

from math import log, sqrt

from audit.analyze import GOOD, MISS, canonical, classify, radius, wilson
from bestia.estimates import gap
from bestia.policies import PASSING
from run_campaign import Job

from .selection import DESIGN, require


def side(action: str) -> str:
    return "pass" if action in PASSING else "enter"


def decision(
    job: Job,
    hand: str,
    mode: str,
    prior: str,
    record: dict,
    s: dict | None,
    family: int,
) -> dict:
    old = record["original"]
    new = record["trained"]["winner"]
    n = s["n"] if s else 0
    before = after = {"level": MISS, "entry_level": MISS, "regret_lower": None}
    delta = se = lower = upper = None
    equivalent = canonical(old, hand, prior, job.table - job.position) == canonical(
        new, hand, prior, job.table - job.position
    )
    if s:
        require(s["effective"] == n, "Expected a single class")

        def assess(action: str) -> dict:
            return classify(
                job, hand, prior, n, {"winner": action}, s["actions"], s["pairs"]
            )

        before = assess(old)
        after = assess(new) if new != old else before
        delta, se = gap(s, new, old) if new != old else (0.0, 0.0)
        if equivalent:
            require(abs(delta) < 1e-12 and not se, "Rule-equivalent plans differ")
            lower = upper = 0.0
        elif se is not None:
            span = 2 if "fold" in (old, new) else 4
            half = radius(se, span, n, 1, family)
            lower = max(-span / 2, delta - half)
            upper = min(span / 2, delta + half)
    if n < DESIGN["minimum_validation"]:
        reason = "insufficient_validation"
    elif record["fallback"]:
        reason = "unseen_in_training"
    elif old == new:
        reason = "agreement"
    elif equivalent:
        reason = "equivalent"
    elif lower is None or lower <= DESIGN["economic_margin"]:
        reason = "gain_not_established"
    elif after["level"] not in GOOD:
        reason = "candidate_not_supported"
    else:
        reason = "accepted"
    accepted = reason == "accepted"
    final = new if accepted else old
    grade = after if accepted else before

    def transition(a: str, b: str) -> str:
        return f"{a}->{b}" if a != b else "unchanged"

    return {
        "original_action": old,
        "trained_action": new,
        "action": final,
        "original_level": record["original_level"],
        "original_on_fresh_level": before["level"],
        "trained_level": after["level"],
        "level": grade["level"],
        "original_on_fresh_entry_level": before["entry_level"],
        "trained_entry_level": after["entry_level"],
        "entry_level": grade["entry_level"],
        "train_n": record["train_n"],
        "training_fallback": record["fallback"],
        "validation_n": n,
        "effective": n,
        "original_fresh_ev": s["actions"][old]["ev"] if s else None,
        "trained_fresh_ev": s["actions"][new]["ev"] if s else None,
        "paired_gain": delta,
        "paired_gain_se": se,
        "gain_lower": lower,
        "gain_upper": upper,
        "accepted_gain": delta if accepted else (0 if n else None),
        "status": reason,
        "accepted": accepted,
        "entry": side(final),
        "entry_change": transition(side(old), side(final)),
        "proposal": transition(old, new),
        "change": transition(old, final),
        "exchange_switch": {old, final} == {"keep", "H3"},
        "redeal_switch": old != final and bool({old, final} & {"few", "redeal"}),
        "opposed": bool(grade["regret_lower"]),
        "needs_review": grade["level"] not in GOOD
        or reason
        in {"unseen_in_training", "candidate_not_supported", "gain_not_established"},
        "mode_b": mode == "B",
    }


def action_metrics(v: dict, n: int) -> dict:
    """All-deal success includes zeros for cancellation or non-participation."""
    won = sum(v["events"].get(f"t{i}", 0) for i in range(1, 4))
    success = won / n
    require(abs(success - (v["q"] - v["risk"])) < 1e-10, "Success mismatch")
    lo, hi = wilson(success, n)
    risk_lo, risk_hi = wilson(v["risk"], n)
    return {
        **{
            k: v[k]
            for k in (
                "active",
                "changed_rate",
                "q",
                "q_se",
                "ev",
                "ev_se",
                "risk",
                "risk_se",
                "tricks",
                "tricks_se",
                "active_ev",
                "active_ev_se",
                "active_risk",
                "active_risk_se",
                "active_tricks",
                "active_tricks_se",
            )
        },
        "success": success,
        "success_low": lo,
        "success_high": hi,
        "success_se": sqrt(success * (1 - success) / (n - 1)) if n > 1 else None,
        "risk_low": risk_lo,
        "risk_high": risk_hi,
        "active_success": won / v["active"] if v["active"] else None,
    }


def exchange_metrics(s: dict) -> dict:
    """Keep minus H3 for risk, H3 minus keep for EV. Both are paired."""
    n = s["n"]
    keep = s["actions"]["keep"]
    h3 = s["actions"]["H3"]
    reduction = 100 * (keep["risk"] - h3["risk"])
    # The per-draw signed binary difference lies in [-1,1].
    half = 100 * sqrt(2 * log(40) / n)
    delta, se = gap(s, "H3", "keep")
    return {
        "h3_minus_keep_ev": delta,
        "paired_se": se,
        "risk_reduction_pp": reduction,
        "risk_lower_pp": max(-100, reduction - half),
        "risk_upper_pp": min(100, reduction + half),
        "effective": n,
        "keep_active": keep["active"],
        "h3_active": h3["active"],
    }
