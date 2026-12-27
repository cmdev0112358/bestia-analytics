from dataclasses import FrozenInstanceError, replace
from fractions import Fraction
from random import Random

import pytest

from bestia.cards import Card, Rank, Suit, create_deck
from bestia.rules import (
    BASE_STAKE,
    MODE_A,
    MODE_B,
    CancellationReason,
    cancellation_reason,
    deal_round,
    first_trick_leader,
    legal_cards,
    next_dealer,
    seat_order,
    settle_round,
    trick_order,
)


def test_house_mode_presets_are_fixed():
    assert (MODE_A.max_exchange, MODE_A.redeal_draw_count) == (0, 3)
    assert (MODE_B.max_exchange, MODE_B.redeal_draw_count) == (2, 4)
    assert (MODE_A.redeal_discard_count, MODE_B.redeal_discard_count) == (0, 1)
    assert MODE_A.mandatory_overtaking and MODE_B.mandatory_overtaking
    with pytest.raises(FrozenInstanceError):
        MODE_A.max_exchange = 2


def test_explicit_no_overtaking_experiment_preserves_follow_suit():
    config = replace(
        MODE_A, name="experimental_no_overtaking", mandatory_overtaking=False
    )
    hand = [
        Card(Suit.SPADE, Rank.DUE),
        Card(Suit.SPADE, Rank.CINQUE),
        Card(Suit.DENARI, Rank.ASSO),
    ]
    trick = [Card(Suit.SPADE, Rank.QUATTRO)]
    indicator = Card(Suit.DENARI, Rank.FANTE)

    assert legal_cards(hand, trick, indicator, force_top_trump=False) == [hand[1]]
    assert (
        legal_cards(
            hand,
            trick,
            indicator,
            force_top_trump=False,
            mandatory_overtaking=config.mandatory_overtaking,
        )
        == hand[:2]
    )


@pytest.mark.parametrize("seated_count", range(5, 11))
@pytest.mark.parametrize("config", [MODE_A, MODE_B])
def test_deal_partitions_entire_deck(seated_count, config):
    setup = deal_round(seated_count, config, Random(42))
    cards = [card for hand in setup.hands for card in hand]
    cards += [setup.trump_indicator, *setup.draw_pool]

    assert len(setup.hands) == seated_count
    assert all(len(hand) == 3 for hand in setup.hands)
    assert len(setup.draw_pool) == 39 - 3 * seated_count
    assert len(cards) == len(set(cards)) == 40
    assert set(cards) == set(create_deck())
    assert setup.config == config


def test_seeded_deal_reproducibility_and_rng_progress():
    rng = Random(31)
    first = deal_round(5, MODE_A, rng)
    second = deal_round(5, MODE_A, rng)
    assert first == deal_round(5, MODE_A, Random(31))
    assert first != second


def test_deal_uses_counterclockwise_order():
    shuffled = create_deck()
    Random(7).shuffle(shuffled)
    setup = deal_round(5, MODE_A, Random(7), dealer=2)
    assert setup.declaration_order == (3, 4, 0, 1, 2)
    for offset, seat in enumerate(setup.declaration_order):
        assert setup.hands[seat] == tuple(shuffled[offset:15:5])
    assert setup.trump_indicator == shuffled[15]
    assert setup.draw_pool == tuple(shuffled[16:])


@pytest.mark.parametrize("size,dealer", [(4, 0), (11, 0), (5, -1), (5, 5)])
def test_invalid_table_rejected(size, dealer):
    with pytest.raises(ValueError):
        deal_round(size, MODE_A, Random(0), dealer=dealer)


def test_dealer_rotation_and_trick_order():
    assert seat_order(5) == (1, 2, 3, 4, 0)
    assert next_dealer(5, 0) == 1
    assert next_dealer(5, 4) == 0
    leader = first_trick_leader(5, 0, (0, 3))
    assert leader == 3
    assert trick_order(5, leader, (0, 2, 3)) == (3, 0, 2)
    assert trick_order(5, 2, (0, 2, 3)) == (2, 3, 0)


@pytest.mark.parametrize("active,leader", [((1, 1), 1), ((1, 2), 3), ((1,), 1)])
def test_invalid_trick_order_rejected(active, leader):
    with pytest.raises(ValueError):
        trick_order(5, leader, active)


@pytest.mark.parametrize(
    "declared,redealt,expected",
    [
        ((), (), CancellationReason.NO_DECLARER),
        ((3,), (), CancellationReason.LONE_DECLARER_WITHDRAWS),
        ((3,), (2,), None),
        ((3, 0), (), None),
        ((3, 0), (2,), None),
    ],
)
def test_cancellation_rules(declared, redealt, expected):
    assert cancellation_reason(5, declared, redealt) is expected


@pytest.mark.parametrize(
    "declared,redealt",
    [
        ((), (1,)),
        ((1,), (1,)),
        ((1, 1), ()),
        ((5,), ()),
    ],
)
def test_invalid_participation_rejected(declared, redealt):
    with pytest.raises(ValueError):
        cancellation_reason(5, declared, redealt)


def test_exact_settlement_distinguishes_fold_from_bestia():
    result = settle_round(Fraction(9, 10), (2, None, 1, 0, 0))
    assert result.payouts == (Fraction(3, 5), 0, Fraction(3, 10), 0, 0)
    assert result.penalties == (0, 0, 0, Fraction(9, 10), Fraction(9, 10))
    assert result.normalized_payoffs == (Fraction(2, 3), 0, Fraction(1, 3), -1, -1)
    assert sum(result.payouts) == result.pot
    assert sum(result.penalties) == result.carryover == Fraction(9, 5)
    assert result.next_pot == Fraction(21, 10)


def test_settlement_without_penalties():
    result = settle_round(Fraction(1), (1, 1, 1, None, None))
    assert result.carryover == 0
    assert result.next_pot == BASE_STAKE


@pytest.mark.parametrize("reason", list(CancellationReason))
def test_canceled_round_carries_full_pot_and_rotates_dealer(reason):
    rng = Random(15)
    setup = deal_round(5, MODE_A, rng, dealer=4, carryover=Fraction(9, 10))
    assert setup.pot == Fraction(6, 5)
    result = settle_round(setup.pot, (None,) * 5, cancellation=reason)
    assert result.cancellation is reason
    assert result.normalized_payoffs == (0,) * 5
    assert result.payouts == result.penalties == (0,) * 5
    assert result.carryover == setup.pot
    following = deal_round(
        5,
        MODE_A,
        rng,
        dealer=next_dealer(5, setup.dealer),
        carryover=result.carryover,
    )
    assert following.dealer == 0
    assert following.pot == result.next_pot == Fraction(3, 2)


def test_next_dealer_always_adds_stake_after_penalty_funded_round():
    previous = settle_round(Fraction(3, 10), (3, 0, None, None, None))
    following = deal_round(5, MODE_B, Random(5), carryover=previous.carryover)
    assert following.pot == previous.next_pot == Fraction(3, 5)


@pytest.mark.parametrize(
    "tricks",
    [
        (3, None, None, None, None),
        (1, 1, None, None, None),
        (3, 1, 0, None, None),
        (3, -1, 1, None, None),
        (True, 2, None, None, None),
    ],
)
def test_invalid_settlement_rejected(tricks):
    with pytest.raises(ValueError):
        settle_round(Fraction(1), tricks)


def test_invalid_canceled_settlement_rejected():
    with pytest.raises(ValueError):
        settle_round(
            Fraction(1),
            (2, 1, None, None, None),
            cancellation=CancellationReason.NO_DECLARER,
        )


def test_negative_carryover_rejected():
    with pytest.raises(ValueError):
        deal_round(5, MODE_A, Random(0), carryover=Fraction(-1))
