"""Small independent references for the production study, without local data."""

from collections import Counter
from dataclasses import replace
from fractions import Fraction
from statistics import stdev

import pytest

from bestia.estimates import empty, gap, record, summarize
from bestia.policies import Behavior, label, plans
from bestia.rounds import Declaration, DeclarationRecord, DeclarationView
from bestia.rules import MODE_A
from bestia.sampling import Batch
from bestia.study import configure, parse
from bestia.table_study import card


def test_study_addresses_and_action_names() -> None:
    cards = ["Tre-Spade", "Asso-Denari", "Re-Spade", "Due-Spade"]
    contexts, _ = configure(
        parse(
            [
                "--run",
                "reference",
                "--table",
                "7",
                "--dealer",
                "5",
                "--positions",
                "1",
                "2",
                "7",
                "--profiles",
                "usual",
                "--cards",
                *cards,
            ]
        )
    )
    assert [c.seat for c in contexts] == [6, 0, 5]
    c = contexts[0]
    assert label(c.fixed) == "+".join(cards)
    assert c.key.label == "t2_high_tre_asso1_tre0"
    arms = ["fold", "few", "redeal", "keep"]
    assert [p.name for p in plans("A", (), ("H4",))] == arms
    assert [p.name for p in plans("B", (), ("H4",))] == [*arms, "H3"]
    # Even identical seeds must not put training deals in the validation stream.
    train = Batch(c, 9, "train", 0, 1)
    validation = replace(train, stage="validation")
    assert train.stream("deals").getstate() != validation.stream("deals").getstate()


def test_fourth_entry_changes_all_four_profile_thresholds() -> None:
    hand = tuple(map(card, ("Re-Spade", "Due-Denari", "Sei-Coppe")))
    calls = tuple(DeclarationRecord(i, Declaration.PLAY) for i in range(1, 5))
    view = DeclarationView(0, 0, 5, hand, card("Due-Spade"), Fraction(1), MODE_A, calls)
    open_view = replace(
        view,
        prior_declarations=(
            *calls[:3],
            DeclarationRecord(4, Declaration.PASS),
        ),
    )
    # A single middle trump. The cautious mixed seat retains 80% of each rate.
    for profile, opened, crowded in (
        ("usual", 0.65, 0.24),
        ("high", 0.40, 0.12),
        ("mixed", 0.52, 0.192),
        ("mixed_high", 0.32, 0.096),
    ):
        for state, threshold in ((open_view, opened), (view, crowded)):
            for offset in (-0.001, 0.001):
                model = Behavior(
                    profile,
                    ("cautious",) * 5,
                    0.2,
                    0.2,
                    (threshold + offset,) * 5,
                    (0.5,) * 5,
                )
                assert model.accepts(state) is (offset < 0)


def test_matched_histogram_with_withdrawal() -> None:
    # Rows are matched draws. None means withdrawal, zero means a penalty.
    group = empty()
    outcomes = {
        None: (0, Counter(lone_declarer_withdraws=1)),
        0: (-3, Counter(t0=1)),
        1: (1, Counter(t1=1)),
        2: (2, Counter(t2=1)),
        3: (3, Counter(t3=1)),
    }
    for keep, exchange in [(None, None), (0, 1), (0, 2), (1, 1), (3, 0), (2, 2)]:
        record(group, {"keep": outcomes[keep], "H3": outcomes[exchange]})
    summary = summarize([(1, 6, group)])
    keep = summary["actions"]["keep"]
    assert keep["active"] == 5 and keep["canceled"] == 1
    assert [keep[f"p{i}"] for i in range(4)] == pytest.approx([0.4, 0.2, 0.2, 0.2])
    assert keep["risk"] == 1 / 3 and keep["tricks"] == 1 and keep["ev"] == 0
    assert keep["q"] - keep["risk"] == pytest.approx(0.5)
    # Individual increments in thirds are 0, 4, 5, 0, -6, 0.
    assert gap(summary, "H3", "keep") == pytest.approx(
        (1 / 6, stdev([0, 4, 5, 0, -6, 0]) / (3 * 6**0.5))
    )
