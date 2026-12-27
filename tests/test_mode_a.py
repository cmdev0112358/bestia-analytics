from dataclasses import FrozenInstanceError
from random import Random

import pytest

from bestia.cards import create_deck
from bestia.rounds import (
    V1_SCENARIO,
    Declaration,
    RedealAction,
    RedealOutcome,
    play_mode_a_round,
)
from bestia.rules import MODE_A, MODE_B, CancellationReason, deal_round, trick_order
from bestia.simulation import simulate_mode_a_round
from bestia.strategies import always_redeal, never_redeal, probabilistic_redeal


def _play(view):
    return view.legal_cards[0]


def _declare_only(seat):
    def declare(view):
        return Declaration.PLAY if view.seat == seat else Declaration.PASS

    return declare


def _check_zone_partition(result):
    cards = [
        *(record.card for trick in result.tricks for record in trick.plays),
        *(card for hand in result.remaining_hands for card in hand),
        *result.discarded_cards,
        *result.draw_pool,
        result.trump_indicator,
    ]
    assert len(cards) == len(set(cards)) == 40
    assert set(cards) == set(create_deck())


def test_no_declarer_never_offers_redeals_or_plays():
    setup = deal_round(5, MODE_A, Random(0))

    def unexpected(view):
        pytest.fail("No further decision is allowed.")

    result = play_mode_a_round(
        setup, lambda view: Declaration.PASS, unexpected, redeal=unexpected
    )
    assert result.settlement.cancellation is CancellationReason.NO_DECLARER
    assert result.redeals == result.tricks == result.active_seats == ()
    assert result.draw_pool == setup.draw_pool
    assert result.settlement.carryover == setup.pot
    _check_zone_partition(result)


def test_lone_declarer_withdraws_when_all_passers_fold():
    setup = deal_round(5, MODE_A, Random(7))
    result = play_mode_a_round(setup, _declare_only(3), _play, redeal=never_redeal)
    assert result.settlement.cancellation is CancellationReason.LONE_DECLARER_WITHDRAWS
    assert [r.seat for r in result.redeals] == [1, 2, 4, 0]
    assert all(r.outcome is RedealOutcome.FOLDED for r in result.redeals)
    assert result.remaining_hands == setup.hands
    assert result.discarded_cards == ()
    assert result.settlement.normalized_payoffs == (0,) * 5
    _check_zone_partition(result)


def test_one_declarer_and_earlier_redealer_play_with_correct_lead():
    setup = deal_round(5, MODE_A, Random(11))
    views = []

    def redeal(view):
        return RedealAction.REQUEST if view.seat == 2 else RedealAction.FOLD

    def play(view):
        views.append(view)
        return _play(view)

    result = play_mode_a_round(setup, _declare_only(3), play, redeal=redeal)
    assert result.scenario == V1_SCENARIO
    assert result.active_seats == (2, 3)
    assert result.tricks[0].plays[0].seat == 3
    assert tuple(p.seat for p in result.tricks[0].plays) == (3, 2)
    assert len(result.tricks) == 3
    assert result.discarded_cards == setup.hands[2]
    assert result.draw_pool == setup.draw_pool[3:]
    redealer_views = [v for v in views if v.seat == 2]
    assert redealer_views[0].hand == setup.draw_pool[:3]
    assert all(v.original_hand == setup.hands[2] for v in redealer_views)
    assert {p.card for t in result.tricks for p in t.plays if p.seat == 2} == set(
        setup.draw_pool[:3]
    )
    assert result.settlement.tricks[0] is None
    assert result.settlement.tricks[1] is None
    assert result.settlement.tricks[4] is None
    _check_zone_partition(result)


def test_two_declarers_play_without_redeals():
    setup = deal_round(5, MODE_A, Random(1))
    result = play_mode_a_round(
        setup,
        lambda v: Declaration.PLAY if v.seat in (1, 4) else Declaration.PASS,
        _play,
        redeal=never_redeal,
    )
    assert result.active_seats == (1, 4)
    assert result.settlement.cancellation is None
    assert result.requested_redeals == 0
    assert len(result.tricks) == 3


@pytest.mark.parametrize("size", range(5, 11))
def test_sequential_capacity_and_card_zones(size):
    setup = deal_round(size, MODE_A, Random(72), dealer=0)
    views = []

    def redeal(view):
        views.append(view)
        return always_redeal(view)

    result = play_mode_a_round(setup, _declare_only(1), _play, redeal=redeal)
    capacity = min(size - 1, len(setup.draw_pool) // 3)
    assert result.requested_redeals == result.accepted_redeals == capacity
    assert result.unavailable_redeals == size - 1 - capacity
    assert result.capacity_denied_redeals == 0
    assert len(views) == capacity
    passers = setup.declaration_order[1:]
    assert tuple(v.seat for v in views) == passers[:capacity]
    assert [r.outcome for r in result.redeals] == (
        [RedealOutcome.ACCEPTED] * capacity
        + [RedealOutcome.UNAVAILABLE] * (size - 1 - capacity)
    )
    assert result.draw_pool == setup.draw_pool[3 * capacity :]
    assert len(result.discarded_cards) == 3 * capacity
    for i, view in enumerate(views):
        assert view.hand == setup.hands[view.seat]
        assert view.drawable_count == len(setup.draw_pool) - 3 * i
        assert view.prior_redeals == result.redeals[:i]
        assert not hasattr(view, "draw_pool")
        assert not hasattr(view, "hands")
    with pytest.raises(FrozenInstanceError):
        views[0].seat = 0
    for i, trick in enumerate(result.tricks):
        leader = 1 if i == 0 else result.tricks[i - 1].winner
        assert tuple(p.seat for p in trick.plays) == trick_order(
            size, leader, result.active_seats
        )
    for seat in passers[capacity:]:
        assert result.remaining_hands[seat] == setup.hands[seat]
        assert result.settlement.tricks[seat] is None
        assert result.settlement.normalized_payoffs[seat] == 0
    assert sum(result.settlement.payouts) == setup.pot
    assert sum(result.settlement.penalties) == result.settlement.carryover
    _check_zone_partition(result)


def test_invalid_redeal_action_and_wrong_mode_are_rejected():
    setup = deal_round(5, MODE_A, Random(2))
    with pytest.raises(TypeError, match="Invalid redeal"):
        play_mode_a_round(setup, _declare_only(1), _play, redeal=lambda view: True)
    setup_b = deal_round(5, MODE_B, Random(2))
    with pytest.raises(ValueError, match="Mode A"):
        play_mode_a_round(setup_b, _declare_only(1), _play, redeal=always_redeal)


@pytest.mark.parametrize("probability,expected", [(0, 0), (1, 4)])
def test_probability_policy_endpoints(probability, expected):
    result = simulate_mode_a_round(
        Random(0),
        redeal=probabilistic_redeal(probability, Random(8)),
        declare=_declare_only(1),
    )
    assert result.accepted_redeals == expected


def test_probability_policy_reproducibility():
    def run():
        rng = Random(15)
        policy = probabilistic_redeal(0.5, Random(33))
        return [
            simulate_mode_a_round(rng, redeal=policy, declare=_declare_only(1))
            for _ in range(20)
        ]

    assert run() == run()
    with pytest.raises(ValueError):
        probabilistic_redeal(1.1, Random(0))
