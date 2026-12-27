from collections import Counter
from fractions import Fraction
from itertools import combinations
from math import comb
from random import Random

import pytest

from bestia.cards import Card, Rank, Suit, create_deck
from bestia.hand_classes import (
    HANDS_PER_INDICATOR,
    HandCatalogue,
    HandClass,
    class_count,
    classify_hand,
    sample_joint,
)

INDICATOR = Card(Suit.COPPE, Rank.TRE)
HAND = (
    Card(Suit.COPPE, Rank.FANTE),
    Card(Suit.DENARI, Rank.ASSO),
    Card(Suit.SPADE, Rank.TRE),
)


def test_classification_is_order_independent():
    expected = HandClass(1, Rank.FANTE, 1, 1)
    assert classify_hand(HAND, INDICATOR) == expected
    assert classify_hand(HAND[::-1], INDICATOR) == expected
    assert expected.label == "t1_high_fante_asso1_tre1"


def test_trump_high_cards_not_counted_as_nontrump():
    hand = (
        Card(Suit.COPPE, Rank.ASSO),
        Card(Suit.COPPE, Rank.TRE),
        Card(Suit.COPPE, Rank.DUE),
    )
    assert classify_hand(
        hand, Card(Suit.COPPE, Rank.RE)
    ) == HandClass(3, Rank.ASSO, 0, 0)


@pytest.mark.parametrize("hand", [HAND[:2], (HAND[0], HAND[0], HAND[1]),
                                   (INDICATOR, HAND[1], HAND[2])])
def test_illegal_hand_is_rejected(hand):
    with pytest.raises(ValueError):
        classify_hand(hand, INDICATOR)


@pytest.mark.parametrize("key", [(0, Rank.RE, 0, 0), (1, None, 0, 0),
                                 (2, Rank.RE, 1, 1), (-1, None, 0, 0)])
def test_invalid_class_is_rejected(key):
    with pytest.raises(ValueError):
        HandClass(*key)


@pytest.mark.parametrize("rank", list(Rank))
def test_exact_partition_and_hypergeometric_counts(rank):
    indicator = Card(Suit.COPPE, rank)
    catalogue = HandCatalogue(indicator)
    physical = [hand for hands in catalogue.classes.values() for hand in hands]
    assert len(physical) == len(set(physical)) == HANDS_PER_INDICATOR == 9139
    assert set(physical) == set(combinations(
        [card for card in create_deck() if card != indicator], 3
    ))
    assert sum(map(catalogue.weight, catalogue.classes)) == Fraction(1)
    counts = Counter()
    for key in catalogue.classes:
        assert catalogue.count(key) == class_count(key, indicator)
        counts[key.trump_count] += catalogue.count(key)
    assert counts == {k: comb(9, k) * comb(30, 3-k) for k in range(4)}


def test_impossible_class_has_zero_weight_and_cannot_be_sampled():
    catalogue = HandCatalogue(INDICATOR)
    # Highest held trump cannot equal the visible card.
    impossible = HandClass(1, Rank.TRE, 0, 0)
    assert catalogue.weight(impossible) == class_count(impossible, INDICATOR) == 0
    with pytest.raises(ValueError):
        catalogue.sample(impossible, Random(42))
    # Three trumps cannot all rank at or below Due.
    with pytest.raises(ValueError):
        sample_joint(HandClass(3, Rank.DUE, 0, 0), Random(42))


def test_sampling_is_reproducible_and_returns_only_physical_hands():
    catalogue = HandCatalogue(INDICATOR)
    key = classify_hand(HAND, INDICATOR)

    def draws():
        rng = Random(42)
        return [catalogue.sample(key, rng) for _ in range(50)]

    first = draws()
    assert first == draws()
    assert len(set(first)) > 1
    assert all(hand in catalogue.classes[key] for hand in first)
    with pytest.raises(TypeError):
        catalogue.classes[key] = ()


def test_joint_sampler_excludes_incompatible_indicators_and_repeats():
    key = HandClass(2, Rank.TRE, 1, 0)

    def draws():
        rng = Random(42)
        return [sample_joint(key, rng) for _ in range(100)]

    first = draws()
    assert first == draws()
    assert len(set(first)) > 1
    assert all(indicator.rank != Rank.TRE for _, indicator in first)
    assert all(classify_hand(hand, indicator) == key for hand, indicator in first)
