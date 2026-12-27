"""Fixed arithmetic fixtures only. No deals or simulator invocations."""

import math

import pytest

from .analyze import (
    HIGH,
    INC,
    LOW,
    MISS,
    MOD,
    canonical,
    classify,
    decision,
    grade,
    wilson,
)
from .verify import Job, check_events, check_pair, compare, ratio_check

HAND = "t0_high_none_asso0_tre0"
JOB = Job(5, 1, "usual")


def test_exact_paired_covariance() -> None:
    # Same marginals, positive or negative perfect correlation.
    for q in (0, 8):
        check_pair(2, (0, 2), (0, 2), [0, q])
    for pair in ([0, 10], [2, 8], [0, -1], [0, 1]):
        with pytest.raises(ValueError):
            check_pair(2, (0, 2), (0, 2), pair)


def test_weighted_ratio_and_sparse_cells() -> None:
    ratio_check([(1, 4, 0, 0, 0)], None, None, 1)
    ratio_check([(1, 4, 1, 1, 1)], 1, None, 1)
    ratio_check([(1, 2, 2, 1, 1), (3, 2, 2, 6, 18)], 19 / 8, 0.125, 1)
    ratio_check([(10.368, 250, 1, 3, 9), (0.432, 250, 1, 3, 9)], 1, 0, 3)
    with pytest.raises(ValueError):
        ratio_check([(1, 4, 1, 1, 1)], 1, 0, 1)
    with pytest.raises(ValueError):
        ratio_check([(1, 2, 2, 1, 1)], 0.5, -0.5, 1)


def test_export_comparison() -> None:
    compare(iter([["", "1", "False"]]), [None, 1, False])
    for rows in ([], [["nan"]], [["0", "1"]]):
        with pytest.raises(ValueError):
            compare(iter(rows), [0])


def test_cancelled_and_illegal_events() -> None:
    counts = {"active_count:0": 1, "declarers:0": 1, "no_declarer": 1, "pool:24": 1}
    assert check_events(counts, JOB, "A", "fold", 1, 0) == (0, 0)
    for field in ("exchange:2:1", "t0", "leader:0", "extra"):
        with pytest.raises(ValueError):
            check_events({**counts, field: 1}, JOB, "A", "fold", 1, 0)


@pytest.mark.parametrize(
    ("d", "se", "n", "label"),
    [
        (0.25, 0.01, 2500, HIGH),
        (0.03, 0.01, 2500, MOD),
        (0.021, 0.01, 2500, LOW),
        (0, 0, 2500, INC),
        (-0.2, 0.01, 2500, INC),
        (1, None, 1, MISS),
        (1, 0, 99, MISS),
    ],
)
def test_levels(d: float, se: float | None, n: int, label: str) -> None:
    result, upper, lower, _ = grade([(d, se, 4)] * 3, n)
    assert result == label
    if n >= 100:
        assert 0 <= lower <= upper
        if d < 0:
            assert lower > 0


def test_rule_equivalences() -> None:
    assert canonical("few", HAND, "3", 4) == "fold"
    assert canonical("few", HAND, "1", 1) == "redeal"
    assert canonical("redeal", HAND, "0", 0) == "fold"
    assert canonical("few", HAND, "1", 2) == "few"
    assert canonical("H3", "t2_high_tre_asso1_tre0", "all", 0) == "keep"
    assert canonical("H3", HAND, "all", 0) == "H3"


def test_reversed_pairs_and_structural_tie() -> None:
    metrics = {
        "fold": {"ev": 0},
        "few": {"ev": 0},
        "redeal": {"ev": -0.1},
        "keep": {"ev": -0.2},
    }
    pairs = {"few|fold": [0, 0], "redeal|fold": [-0.1, 0.01], "keep|fold": [-0.2, 0.01]}
    result = classify(
        Job(5, 4, "mixed"), HAND, "3", 2500, {"winner": "fold"}, metrics, pairs
    )
    assert result["level"] == HIGH
    assert result["margin"] == 0.1 and result["top_gap"] == 0
    assert result["equivalent"] == "few"


def test_unseen_history() -> None:
    train = {("A", HAND, "all"): (250, {"winner": "keep"}, {}, {})}
    result = decision(JOB, "A", HAND, "0", train, {}, 80960)
    assert result["fallback"] and result["level"] == MISS and "ev" not in result


def test_wilson_endpoints() -> None:
    low, high = wilson(0, 2500)
    assert math.isclose(low, 0, abs_tol=1e-12) and 0.0015 < high < 0.0016
    assert wilson(1, 2500) == pytest.approx((1 - high, 1))


def test_policy_moments_and_delta() -> None:
    from .policy import evaluate
    from .verify import TOTAL

    choice = {"winner": "fold"}
    zero = {"ev": 0, "ev_se": 0}
    val = {
        ("A", HAND, "all"): (2, choice, {"fold": zero}, {}),
        ("A", HAND, "0"): (1, choice, {"fold": zero}, {}),
        ("A", HAND, "1"): (
            1,
            {"winner": "keep"},
            {"keep": {"ev": 1, "ev_se": None}},
            {"fold|keep": [-1, None]},
        ),
    }
    out = evaluate(Job(5, 2, "usual"), "A", {HAND: TOTAL}, val)
    assert out["difference"] == out["conditional_ev"] == 0.5
    assert out["difference_se"] == out["conditional_ev_se"] == 0.5
