from random import Random

import pytest

from bestia.cards import Card, Rank, Suit, create_deck
from bestia.rounds import Declaration
from bestia.rules import MODE_A, deal_conditioned_round
from bestia.simulation import simulate_mode_a_round
from bestia.strategies import never_redeal

HAND = (
    Card(Suit.SPADE, Rank.ASSO),
    Card(Suit.COPPE, Rank.RE),
    Card(Suit.DENARI, Rank.DUE),
)
INDICATOR = Card(Suit.DENARI, Rank.TRE)


@pytest.mark.parametrize("seated_count", range(5, 11))
def test_conditioned_setup_partitions_deck(seated_count):
    kwargs = {
        "evaluated_seat": 2,
        "known_hand": HAND,
        "trump_indicator": INDICATOR,
        "dealer": 1,
    }
    setup = deal_conditioned_round(seated_count, MODE_A, Random(19), **kwargs)
    assert setup == deal_conditioned_round(seated_count, MODE_A, Random(19), **kwargs)
    assert setup.hands[2] == HAND
    assert setup.trump_indicator == INDICATOR
    assert len(setup.draw_pool) == 39 - 3 * seated_count
    cards = [c for h in setup.hands for c in h] + [INDICATOR, *setup.draw_pool]
    assert len(cards) == len(set(cards)) == 40
    assert set(cards) == set(create_deck())


def test_conditioned_round_preserves_initial_information():
    seen = []

    def declare(view):
        if view.seat == 3:
            seen.append(view.hand)
        return Declaration.PASS

    rng = Random(12)
    for _ in range(5):
        result = simulate_mode_a_round(
            rng,
            redeal=never_redeal,
            known_hand=HAND,
            trump_indicator=INDICATOR,
            evaluated_seat=3,
            declare=declare,
        )
        assert result.trump_indicator == INDICATOR
    assert seen == [HAND] * 5


def test_rejects_invalid_conditioning():
    with pytest.raises(ValueError):
        deal_conditioned_round(
            5,
            MODE_A,
            Random(0),
            evaluated_seat=1,
            known_hand=HAND,
            trump_indicator=HAND[0],
        )
    with pytest.raises(ValueError):
        simulate_mode_a_round(Random(0), redeal=never_redeal, known_hand=HAND)
