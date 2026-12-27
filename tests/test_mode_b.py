from dataclasses import FrozenInstanceError
from random import Random

import pytest

from bestia.cards import Card, Rank, Suit, create_deck
from bestia.metrics import summarize_trials
from bestia.rounds import (
    V2_SCENARIO,
    Declaration,
    RedealOutcome,
    play_mode_b_round,
)
from bestia.rules import (
    MODE_A,
    MODE_B,
    CancellationReason,
    deal_round,
    legal_exchange_sets,
)
from bestia.simulation import simulate_mode_a_round, simulate_mode_b_round
from bestia.strategies import (
    always_redeal,
    baseline_exchange,
    baseline_redeal_discard,
    exchange_below,
    fixed_exchange,
    keep_all_cards,
    never_redeal,
)


def _play(view):
    return view.legal_cards[0]


def _declare(*seats):
    def decide(view):
        return Declaration.PLAY if view.seat in seats else Declaration.PASS

    return decide


def _max_exchange(view):
    return view.legal_discard_sets[-1]


def _first_discard(view):
    return view.hand[0]


def _partition(result):
    cards = [
        *(record.card for trick in result.tricks for record in trick.plays),
        *(card for hand in result.remaining_hands for card in hand),
        *result.discarded_cards,
        *result.draw_pool,
        result.trump_indicator,
    ]
    assert len(cards) == len(set(cards)) == 40
    assert set(cards) == set(create_deck())


@pytest.mark.parametrize("capacity,expected", [(0, 1), (1, 4), (2, 7), (20, 7)])
def test_legal_exchange_sets(capacity, expected):
    hand = tuple(create_deck()[:3])
    sets = legal_exchange_sets(hand, 2, capacity)
    assert len(sets) == expected
    assert sets[0] == ()
    assert all(len(s) <= min(2, capacity) for s in sets)
    assert all(set(s).issubset(hand) for s in sets)
    assert len({frozenset(s) for s in sets}) == expected
    assert legal_exchange_sets(hand, 0, capacity) == ((),)


def test_no_declarations_means_no_exchange_redeal_or_play():
    setup = deal_round(5, MODE_B, Random(2))

    def unexpected(view):
        pytest.fail("No decision is allowed after zero declarations.")

    result = play_mode_b_round(
        setup,
        _declare(),
        unexpected,
        exchange=unexpected,
        redeal=unexpected,
        discard=unexpected,
    )
    assert result.scenario == V2_SCENARIO
    assert result.settlement.cancellation is CancellationReason.NO_DECLARER
    assert result.exchanges == result.redeals == result.tricks == ()
    assert result.draw_pool == setup.draw_pool
    _partition(result)


def test_lone_declarer_exchange_then_cancellation():
    setup = deal_round(5, MODE_B, Random(3))
    result = play_mode_b_round(
        setup,
        _declare(1),
        _play,
        exchange=_max_exchange,
        redeal=never_redeal,
        discard=_first_discard,
    )
    assert result.settlement.cancellation is CancellationReason.LONE_DECLARER_WITHDRAWS
    assert result.exchanged_cards == 2
    assert result.active_seats == result.tricks == ()
    assert result.settlement.normalized_payoffs == (0,) * 5
    assert result.settlement.carryover == setup.pot
    assert len(result.discarded_cards) == 2
    assert set(result.remaining_hands[1]) == (
        set(setup.hands[1]) - set(result.discarded_cards) | set(setup.draw_pool[:2])
    )
    _partition(result)


def test_one_complete_exchange_then_four_redeals_and_three_card_shortage():
    setup = deal_round(6, MODE_B, Random(5))
    events = []
    exchanges = []
    redeals = []
    discards = []
    plays = []

    def exchange(view):
        events.append(("exchange", view.seat))
        exchanges.append(view)
        return view.legal_discard_sets[-1]

    def redeal(view):
        events.append(("redeal", view.seat))
        redeals.append(view)
        return always_redeal(view)

    def discard(view):
        events.append(("discard", view.seat))
        discards.append(view)
        return _first_discard(view)

    def play(view):
        plays.append(view)
        return _play(view)

    result = play_mode_b_round(
        setup, _declare(1), play, exchange=exchange, redeal=redeal, discard=discard
    )
    assert events == [
        ("exchange", 1),
        ("redeal", 2),
        ("discard", 2),
        ("redeal", 3),
        ("discard", 3),
        ("redeal", 4),
        ("discard", 4),
        ("redeal", 5),
        ("discard", 5),
    ]
    assert result.active_seats == (1, 2, 3, 4, 5)
    assert result.exchanged_cards == 2
    assert result.requested_redeals == result.accepted_redeals == 4
    assert result.unavailable_redeals == 1
    assert result.capacity_denied_redeals == 0
    assert result.redeals[-1].seat == 0
    assert result.redeals[-1].outcome is RedealOutcome.UNAVAILABLE
    assert (
        result.redeals[-1].draw_pool_before == result.redeals[-1].draw_pool_after == 3
    )
    assert result.draw_pool == setup.draw_pool[18:]
    assert result.remaining_hands[0] == setup.hands[0]
    assert result.settlement.tricks[0] is None
    assert result.settlement.normalized_payoffs[0] == 0
    assert len(result.discarded_cards) == 2 + 4 * 4

    assert exchanges[0].hand == setup.hands[1]
    assert exchanges[0].drawable_count == 21
    for i, (pre, post) in enumerate(zip(redeals, discards)):
        assert pre.hand == setup.hands[pre.seat]
        assert pre.exchanges == result.exchanges
        assert pre.drawable_count == 19 - i * 4
        fresh = setup.draw_pool[2 + 4 * i : 6 + 4 * i]
        assert post.hand == fresh
        assert post.original_hand == setup.hands[post.seat]
        assert post.redeals[-1].outcome is RedealOutcome.ACCEPTED
        assert post.drawable_count == pre.drawable_count - 4
        assert not hasattr(pre, "draw_pool")
        assert not hasattr(post, "draw_pool")
        assert not hasattr(post, "hands")
        first_play = next(v for v in plays if v.seat == pre.seat)
        assert set(first_play.hand) == set(fresh[1:])
        assert first_play.own_discarded_cards == (*pre.hand, fresh[0])

    declarer_play = next(v for v in plays if v.seat == 1)
    assert set(declarer_play.hand) == (
        set(setup.hands[1]) - set(exchanges[0].legal_discard_sets[-1])
        | set(setup.draw_pool[:2])
    )
    assert result.tricks[0].plays[0].seat == 1
    assert sum(result.settlement.payouts) == setup.pot
    assert sum(result.settlement.penalties) == result.settlement.carryover
    with pytest.raises(FrozenInstanceError):
        exchanges[0].seat = 2
    _partition(result)


def test_ten_seat_capacity_restricts_exchange_to_one_then_zero():
    setup = deal_round(10, MODE_B, Random(33))
    views = []

    def exchange(view):
        views.append(view)
        return _max_exchange(view)

    def unavailable(view):
        pytest.fail("Cannot offer a four-card redeal with an empty draw pool.")

    result = play_mode_b_round(
        setup,
        _declare(1, 2, 3, 4, 5, 6),
        _play,
        exchange=exchange,
        redeal=unavailable,
        discard=_first_discard,
    )
    assert [r.seat for r in result.exchanges] == [1, 2, 3, 4, 5, 6]
    assert [r.count for r in result.exchanges] == [2, 2, 2, 2, 1, 0]
    assert [r.draw_pool_before for r in result.exchanges] == [9, 7, 5, 3, 1, 0]
    assert [len(v.legal_discard_sets) for v in views] == [7, 7, 7, 7, 4, 1]
    assert result.exchanged_cards == 9
    assert result.draw_pool == ()
    assert result.unavailable_redeals == 4
    assert result.accepted_redeals == 0
    assert len(result.tricks) == 3
    _partition(result)


@pytest.mark.parametrize("bad_choice", ["duplicate", "foreign", "three", "list"])
def test_illegal_exchange_actions_rejected(bad_choice):
    setup = deal_round(5, MODE_B, Random(61))

    def exchange(view):
        if bad_choice == "duplicate":
            return (view.hand[0], view.hand[0])
        if bad_choice == "foreign":
            return (view.trump_indicator,)
        if bad_choice == "three":
            return view.hand
        return list(view.hand[:1])

    with pytest.raises((ValueError, TypeError)):
        play_mode_b_round(
            setup,
            _declare(1, 2),
            _play,
            exchange=exchange,
            redeal=never_redeal,
            discard=_first_discard,
        )


def test_capacity_invalid_exchange_is_rejected_not_silently_truncated():
    setup = deal_round(10, MODE_B, Random(15))

    def exchange(view):
        return view.hand[:2]

    with pytest.raises(ValueError, match="Illegal exchange"):
        play_mode_b_round(
            setup,
            _declare(1, 2, 3, 4, 5),
            _play,
            exchange=exchange,
            redeal=never_redeal,
            discard=_first_discard,
        )


def test_redeal_discard_must_be_one_of_fresh_cards():
    setup = deal_round(5, MODE_B, Random(4))
    with pytest.raises(ValueError, match="Illegal redeal discard"):
        play_mode_b_round(
            setup,
            _declare(1),
            _play,
            exchange=keep_all_cards,
            redeal=always_redeal,
            discard=lambda view: view.original_hand[0],
        )


def test_mode_b_rejects_mode_a_setup():
    setup = deal_round(5, MODE_A, Random(0))
    with pytest.raises(ValueError, match="Mode B"):
        play_mode_b_round(
            setup,
            _declare(1),
            _play,
            exchange=keep_all_cards,
            redeal=always_redeal,
            discard=_first_discard,
        )


def test_baseline_exchange_threshold_and_explicit_fallback():
    hand = (
        Card(Suit.SPADE, Rank.DUE),
        Card(Suit.SPADE, Rank.SETTE),
        Card(Suit.DENARI, Rank.DUE),
    )
    indicator = Card(Suit.DENARI, Rank.TRE)
    observed = []

    def exchange(view):
        if view.seat == 1:
            observed.append(view)
            assert set(baseline_exchange(view)) == set(hand[:2])
            assert exchange_below(Rank.SETTE)(view) == (hand[0],)
            policy = fixed_exchange((hand[1], hand[0]), fallback=keep_all_cards)
            assert policy(view) == (hand[1], hand[0])
            return policy(view)
        return keep_all_cards(view)

    simulate_mode_b_round(
        Random(1),
        evaluated_seat=1,
        known_hand=hand,
        trump_indicator=indicator,
        declare=_declare(1, 2),
        exchange=exchange,
        redeal=never_redeal,
    )
    from dataclasses import replace

    short = replace(
        observed[0],
        drawable_count=1,
        legal_discard_sets=legal_exchange_sets(hand, 2, 1),
    )
    policy = fixed_exchange(hand[:2], fallback=baseline_exchange)
    assert policy(short) == (hand[0],)


@pytest.mark.parametrize("seated_count", range(5, 11))
def test_seeded_baseline_invariants(seated_count):
    left, right = Random(31), Random(31)
    for _ in range(10):
        result = simulate_mode_b_round(
            left, seated_count=seated_count, redeal=always_redeal
        )
        assert result == simulate_mode_b_round(
            right, seated_count=seated_count, redeal=always_redeal
        )
        assert len(result.draw_pool) == 39 - 3 * seated_count - (
            result.exchanged_cards + 4 * result.accepted_redeals
        )
        assert (
            len(result.discarded_cards)
            == result.exchanged_cards + 4 * result.accepted_redeals
        )
        _partition(result)
        if result.active_seats:
            assert len(result.tricks) == 3
            assert sum(result.settlement.payouts) == result.settlement.pot
            assert len(result.active_seats) >= 2


def test_exchange_and_active_player_statistics():
    results = [
        simulate_mode_b_round(
            Random(seed),
            declare=_declare(1, 2),
            exchange=_max_exchange,
            redeal=never_redeal,
        )
        for seed in range(3)
    ]
    summary = summarize_trials(results, 1)
    assert summary.exchange_size_counts == (0, 0, 6)
    assert summary.evaluated_exchange_sizes == (0, 0, 3)
    assert summary.exchanged_cards == 12
    assert summary.active_player_counts == (0, 0, 3, 0, 0, 0)
    assert summary.remaining_draw_pool.value == 20
    mode_a = summarize_trials(
        [simulate_mode_a_round(Random(0), redeal=always_redeal)], 1
    )
    assert mode_a.exchange_size_counts == (0, 0, 0)


def test_h7_discards_weakest_nontrump():
    saw_discard = []

    def discard(view):
        saw_discard.append(view)
        result = baseline_redeal_discard(view)
        assert result == min(
            view.hand,
            key=lambda card: (
                card.suit == view.trump_indicator.suit,
                card.rank,
                card.suit.value,
            ),
        )
        return result

    simulate_mode_b_round(
        Random(5),
        declare=_declare(1),
        exchange=keep_all_cards,
        redeal=always_redeal,
        discard=discard,
    )
    assert len(saw_discard) == 4


def test_exchange_order_and_public_history_with_nonzero_dealer():
    setup = deal_round(5, MODE_B, Random(45), dealer=2)
    views = []

    def exchange(view):
        views.append(view)
        assert not hasattr(view, "draw_pool")
        assert not hasattr(view, "hands")
        return _max_exchange(view)

    result = play_mode_b_round(
        setup,
        _declare(3, 0),
        _play,
        exchange=exchange,
        redeal=never_redeal,
        discard=_first_discard,
    )
    assert [v.seat for v in views] == [3, 0]
    assert views[0].prior_exchanges == ()
    assert views[1].prior_exchanges == result.exchanges[:1]
    assert views[1].drawable_count == views[0].drawable_count - 2
    assert views[1].hand == setup.hands[0]
    assert result.tricks[0].plays[0].seat == 3


def test_redealer_earlier_than_declarer_does_not_open_first_trick():
    result = simulate_mode_b_round(
        Random(14), declare=_declare(3), exchange=keep_all_cards, redeal=always_redeal
    )
    assert result.active_seats == (1, 2, 3, 4, 0)
    assert result.tricks[0].plays[0].seat == 3


def test_modes_match_when_exchange_and_redeal_policies_do_nothing():
    for seed in range(10):
        a = simulate_mode_a_round(Random(seed), redeal=never_redeal)
        b = simulate_mode_b_round(
            Random(seed), exchange=keep_all_cards, redeal=never_redeal
        )
        assert a.declarations == b.declarations
        assert a.active_seats == b.active_seats
        assert a.tricks == b.tricks
        assert a.settlement == b.settlement
        assert a.draw_pool == b.draw_pool
        assert a.discarded_cards == b.discarded_cards == ()
