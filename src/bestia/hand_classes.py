"""Exact initial-hand classification, independent of play policies and simulation."""

from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import combinations
from math import comb
from random import Random
from types import MappingProxyType

from bestia.cards import Card, Rank, create_deck

Hand = tuple[Card, Card, Card]
HANDS_PER_INDICATOR = comb(39, 3)
JOINT_OUTCOME_COUNT = 40 * HANDS_PER_INDICATOR


@dataclass(frozen=True, slots=True)
class HandClass:
    """A partition based only on the initial hand and visible trump indicator.

    Trump strength is the highest held trump's actual rank. Non-trump Asso
    and Tre counts are separate, so no high card is counted twice.
    """

    trump_count: int
    highest_trump: Rank | None
    nontrump_asso: int
    nontrump_tre: int

    def __post_init__(self) -> None:
        if not 0 <= self.trump_count <= 3:
            raise ValueError("Trump count must be between zero and three.")
        if (self.highest_trump is None) != (self.trump_count == 0):
            raise ValueError("Highest trump is defined exactly when trumps are held.")
        if self.highest_trump is not None and not isinstance(self.highest_trump, Rank):
            raise ValueError("Highest trump must be a card rank.")
        if (
            min(self.nontrump_asso, self.nontrump_tre) < 0
            or self.nontrump_asso + self.nontrump_tre > 3 - self.trump_count
        ):
            raise ValueError("Invalid non-trump high-card counts.")

    @property
    def label(self) -> str:
        highest = self.highest_trump.name.lower() if self.highest_trump else "none"
        return (
            f"t{self.trump_count}_high_{highest}"
            f"_asso{self.nontrump_asso}_tre{self.nontrump_tre}"
        )


def _classify(hand: Sequence[Card], indicator: Card) -> HandClass:
    trumps = [card.rank for card in hand if card.suit == indicator.suit]
    return HandClass(
        len(trumps),
        max(trumps, default=None),
        sum(card.suit != indicator.suit and card.rank == Rank.ASSO for card in hand),
        sum(card.suit != indicator.suit and card.rank == Rank.TRE for card in hand),
    )


def classify_hand(hand: Sequence[Card], indicator: Card) -> HandClass:
    """Classify a legal three-card initial hand; order is immaterial."""
    fixed = {*hand, indicator}
    if len(hand) != 3 or len(fixed) != 4 or not fixed.issubset(create_deck()):
        raise ValueError("Hand and indicator must be four distinct deck cards.")
    return _classify(hand, indicator)


def class_count(hand_class: HandClass, indicator: Card) -> int:
    """Independent exact count, without enumerating hands.

    After fixing the indicator there are three non-trump Assi, three
    non-trump Tre and 24 other non-trump cards. If the highest trump
    is specified, all remaining trumps must rank below it and the
    visible indicator is excluded.
    """
    if indicator not in create_deck():
        raise ValueError("Indicator must belong to the deck.")
    k = hand_class.trump_count
    a = hand_class.nontrump_asso
    t = hand_class.nontrump_tre
    highest = hand_class.highest_trump
    trump_ways = 1
    if highest is not None:
        if highest == indicator.rank:
            return 0
        lower = sum(rank < highest and rank != indicator.rank for rank in Rank)
        trump_ways = comb(lower, k - 1)
    return trump_ways * comb(3, a) * comb(3, t) * comb(24, 3 - k - a - t)


@dataclass(frozen=True, slots=True, init=False)
class HandCatalogue:
    """All unordered initial hands, conditional on one exact indicator.

    Build once and reuse for simulation. Both the index and its contents
    are read-only; each physical hand appears in exactly one class.
    """

    indicator: Card
    classes: Mapping[HandClass, tuple[Hand, ...]]

    def __init__(self, indicator: Card) -> None:
        deck = create_deck()
        if indicator not in deck:
            raise ValueError("Indicator must belong to the deck.")
        groups: dict[HandClass, list[Hand]] = defaultdict(list)
        for hand in combinations((card for card in deck if card != indicator), 3):
            groups[_classify(hand, indicator)].append(hand)
        object.__setattr__(self, "indicator", indicator)
        object.__setattr__(self, "classes", MappingProxyType(
            {key: tuple(hands) for key, hands in groups.items()}
        ))

    def count(self, hand_class: HandClass) -> int:
        return len(self.classes.get(hand_class, ()))

    def weight(self, hand_class: HandClass) -> Fraction:
        """Exact P(class | indicator) before any declarations."""
        return Fraction(self.count(hand_class), HANDS_PER_INDICATOR)

    def sample(self, hand_class: HandClass, rng: Random) -> Hand:
        """One uniform draw within the class, with replacement."""
        hands = self.classes.get(hand_class, ())
        if not hands:
            raise ValueError("Class is impossible for this indicator.")
        return rng.choice(hands)


def sample_joint(
    hand_class: HandClass, rng: Random
) -> tuple[Hand, Card]:
    """Draw uniformly among physical (hand, indicator) pairs in a class.

    Indicators are weighted by their compatible class counts, not chosen
    uniformly. Prefer a reusable HandCatalogue when conditioning on a
    known indicator or drawing many hands from a single indicator.
    """
    counts = [(indicator, class_count(hand_class, indicator))
              for indicator in create_deck()]
    total = sum(count for _, count in counts)
    if total == 0:
        raise ValueError("Class is impossible for every indicator.")
    ticket = rng.randrange(total)
    for indicator, count in counts:
        if ticket < count:
            # Choose independently and uniformly from each disjoint card group.
            # Their Cartesian product is exactly the class membership.
            deck = [card for card in create_deck() if card != indicator]
            highest = hand_class.highest_trump
            selected: list[Card] = []
            if highest is not None:
                selected.append(Card(indicator.suit, highest))
                selected.extend(rng.sample(
                    [card for card in deck
                     if card.suit == indicator.suit and card.rank < highest],
                    hand_class.trump_count - 1,
                ))
            for rank, size in (
                (Rank.ASSO, hand_class.nontrump_asso),
                (Rank.TRE, hand_class.nontrump_tre),
            ):
                selected.extend(rng.sample(
                    [card for card in deck
                     if card.suit != indicator.suit and card.rank == rank],
                    size,
                ))
            selected.extend(rng.sample(
                [card for card in deck if card.suit != indicator.suit
                 and card.rank not in (Rank.ASSO, Rank.TRE)],
                3 - len(selected),
            ))
            # Canonical deck order, matching the enumerated catalogue.
            hand = [card for card in deck if card in selected]
            return (hand[0], hand[1], hand[2]), indicator
        ticket -= count
    raise AssertionError("Joint sample index is out of range.")
