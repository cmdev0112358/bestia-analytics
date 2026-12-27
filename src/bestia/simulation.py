"""Seeded orchestration of individual validation rounds in both modes."""

from collections.abc import Sequence
from fractions import Fraction
from random import Random

from bestia.cards import Card
from bestia.rounds import (
    CardPlayPolicy,
    DeclarationPolicy,
    ExchangePolicy,
    RedealDiscardPolicy,
    RedealPolicy,
    RoundResult,
    play_mode_a_round,
    play_mode_b_round,
    play_v0_round,
)
from bestia.rules import (
    MODE_A,
    MODE_B,
    RoundSetup,
    RuleConfig,
    deal_conditioned_round,
    deal_round,
)
from bestia.strategies import (
    baseline_card_play,
    baseline_declaration,
    baseline_exchange,
    baseline_redeal_discard,
)


def simulate_v0_round(
    rng: Random,
    *,
    seated_count: int = 5,
    config: RuleConfig = MODE_A,
    dealer: int = 0,
    carryover: Fraction = Fraction(0),
    declare: DeclarationPolicy = baseline_declaration,
    play: CardPlayPolicy = baseline_card_play,
) -> RoundResult:
    """Run one reproducible V0 round; do not reseed the supplied generator."""
    setup = deal_round(seated_count, config, rng, dealer=dealer, carryover=carryover)
    return play_v0_round(setup, declare, play)


def simulate_mode_a_round(
    rng: Random,
    *,
    redeal: RedealPolicy,
    seated_count: int = 5,
    config: RuleConfig = MODE_A,
    dealer: int = 0,
    carryover: Fraction = Fraction(0),
    declare: DeclarationPolicy = baseline_declaration,
    play: CardPlayPolicy = baseline_card_play,
    evaluated_seat: int = 0,
    known_hand: Sequence[Card] | None = None,
    trump_indicator: Card | None = None,
) -> RoundResult:
    """Run a complete Mode A round with no implicit redeal preference."""
    setup = _setup_round(
        rng,
        seated_count,
        config,
        dealer,
        carryover,
        evaluated_seat,
        known_hand,
        trump_indicator,
    )
    return play_mode_a_round(setup, declare, play, redeal=redeal)


def simulate_mode_b_round(
    rng: Random,
    *,
    redeal: RedealPolicy,
    seated_count: int = 5,
    config: RuleConfig = MODE_B,
    dealer: int = 0,
    carryover: Fraction = Fraction(0),
    declare: DeclarationPolicy = baseline_declaration,
    play: CardPlayPolicy = baseline_card_play,
    exchange: ExchangePolicy = baseline_exchange,
    discard: RedealDiscardPolicy = baseline_redeal_discard,
    evaluated_seat: int = 0,
    known_hand: Sequence[Card] | None = None,
    trump_indicator: Card | None = None,
) -> RoundResult:
    """Run a complete Mode B round using explicit or baseline policies."""
    setup = _setup_round(
        rng,
        seated_count,
        config,
        dealer,
        carryover,
        evaluated_seat,
        known_hand,
        trump_indicator,
    )
    return play_mode_b_round(
        setup, declare, play, exchange=exchange, redeal=redeal, discard=discard
    )


def _setup_round(
    rng: Random,
    seated_count: int,
    config: RuleConfig,
    dealer: int,
    carryover: Fraction,
    evaluated_seat: int,
    known_hand: Sequence[Card] | None,
    trump_indicator: Card | None,
) -> RoundSetup:
    if (known_hand is None) != (trump_indicator is None):
        raise ValueError("Provide both a known hand and its trump indicator.")
    if known_hand is not None and trump_indicator is not None:
        return deal_conditioned_round(
            seated_count,
            config,
            rng,
            evaluated_seat=evaluated_seat,
            known_hand=known_hand,
            trump_indicator=trump_indicator,
            dealer=dealer,
            carryover=carryover,
        )
    return deal_round(seated_count, config, rng, dealer=dealer, carryover=carryover)
