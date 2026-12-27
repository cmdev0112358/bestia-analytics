"""Explicit baseline strategies, independent of hidden engine state."""

from random import Random

from bestia.cards import Card, Rank, Suit
from bestia.rounds import (
    Declaration,
    DeclarationView,
    ExchangePolicy,
    ExchangeView,
    PlayView,
    RedealAction,
    RedealDiscardView,
    RedealPolicy,
    RedealView,
)
from bestia.rules import winning_card


def baseline_declaration(view: DeclarationView) -> Declaration:
    """H2/H6: declare with at least one trump or any Asso."""
    if any(
        card.suit == view.trump_indicator.suit or card.rank == Rank.ASSO
        for card in view.hand
    ):
        return Declaration.PLAY
    return Declaration.PASS


def _card_strength(card: Card, trump: Suit) -> tuple[bool, int, str]:
    # Use alphabetical Italian suit names as a deterministic final tie-break.
    return card.suit == trump, card.rank, card.suit.value


def baseline_card_play(view: PlayView) -> Card:
    """H4: strongest on lead, weakest winning card or weakest legal card."""
    trump = view.trump_indicator.suit

    def strength(card: Card) -> tuple[bool, int, str]:
        return _card_strength(card, trump)

    if not view.current_trick:
        return max(view.legal_cards, key=strength)
    played = [record.card for record in view.current_trick]
    winning = [
        card
        for card in view.legal_cards
        if winning_card([*played, card], trump) == card
    ]
    return min(winning or view.legal_cards, key=strength)


def never_redeal(view: RedealView) -> RedealAction:
    """Validation/sensitivity policy: fold whenever offered a redeal."""
    return RedealAction.FOLD


def always_redeal(view: RedealView) -> RedealAction:
    """Validation/sensitivity policy: request whenever a redeal is legal."""
    return RedealAction.REQUEST


def probabilistic_redeal(probability: float, rng: Random) -> RedealPolicy:
    """Create an explicit requesting policy using a caller-owned RNG."""
    if not 0 <= probability <= 1:
        raise ValueError("The redeal probability must be between zero and one.")

    def decide(view: RedealView) -> RedealAction:
        if rng.random() < probability:
            return RedealAction.REQUEST
        return RedealAction.FOLD

    return decide


def keep_all_cards(view: ExchangeView) -> tuple[Card, ...]:
    """Explicit no-exchange policy."""
    return ()


def exchange_below(threshold: Rank) -> ExchangePolicy:
    """Exchange weakest non-trump cards below a rank, subject to legal capacity."""

    def decide(view: ExchangeView) -> tuple[Card, ...]:
        trump = view.trump_indicator.suit
        weak = sorted(
            (
                card
                for card in view.hand
                if card.suit != trump and card.rank < threshold
            ),
            key=lambda card: _card_strength(card, trump),
        )
        limit = max(map(len, view.legal_discard_sets))
        return tuple(weak[:limit])

    return decide


def baseline_exchange(view: ExchangeView) -> tuple[Card, ...]:
    """H3: replace weak non-trumps below Fante, within the legal limit."""
    return exchange_below(Rank.FANTE)(view)


def baseline_redeal_discard(view: RedealDiscardView) -> Card:
    """H7: discard the weakest card from the four-card redeal."""
    return min(
        view.hand, key=lambda card: _card_strength(card, view.trump_indicator.suit)
    )


def fixed_exchange(
    discard_set: tuple[Card, ...], *, fallback: ExchangePolicy
) -> ExchangePolicy:
    """Compare a fixed discard set with an explicit legal fallback policy."""
    if len(set(discard_set)) != len(discard_set) or len(discard_set) > 2:
        raise ValueError("A fixed discard set must contain zero to two distinct cards.")
    if not callable(fallback):
        raise TypeError("An explicit fallback policy is required.")

    def decide(view: ExchangeView) -> tuple[Card, ...]:
        if any(set(discard_set) == set(option) for option in view.legal_discard_sets):
            return discard_set
        return fallback(view)

    return decide



def rank_only_redeal_discard(view: RedealDiscardView) -> Card:
    """Experimental opponent policy: ignore trump status when discarding."""
    return min(view.hand, key=lambda card: (card.rank, card.suit.value))
