from collections.abc import Sequence
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction
from itertools import combinations
from random import Random

from bestia.cards import Card, Rank, Suit, create_deck


def _trick_strength(
    card: Card,
    lead_suit: Suit,
    trump: Suit,
) -> tuple[int, int]:
    """Return a card's relative strength within a trick."""

    if card.suit == trump:
        return (2, card.rank)

    if card.suit == lead_suit:
        return (1, card.rank)

    return (0, card.rank)


def winning_card(
    trick: Sequence[Card],
    trump: Suit,
) -> Card:
    """Return the card currently winning the trick."""

    if not trick:
        raise ValueError("The trick cannot be empty.")

    lead_suit = trick[0].suit

    return max(
        trick,
        key=lambda card: _trick_strength(card, lead_suit, trump),
    )


def legal_cards(
    hand: Sequence[Card],
    trick: Sequence[Card],
    trump_indicator: Card,
    *,
    force_top_trump: bool,
    mandatory_overtaking: bool = True,
) -> list[Card]:
    """Return all cards the player is legally allowed to play."""

    if not hand:
        raise ValueError("The hand cannot be empty.")

    trump = trump_indicator.suit

    # Leading a trick
    if not trick:
        required_rank = Rank.TRE if trump_indicator.rank == Rank.ASSO else Rank.ASSO

        required_card = Card(
            suit=trump,
            rank=required_rank,
        )

        if force_top_trump and required_card in hand:
            return [required_card]

        return list(hand)

    lead_suit = trick[0].suit

    # Follow the lead suit whenever possible
    candidates = [card for card in hand if card.suit == lead_suit]

    # Otherwise, play trump if available
    if not candidates:
        candidates = [card for card in hand if card.suit == trump]

    # Otherwise, any card is allowed
    if not candidates:
        candidates = list(hand)

    if not mandatory_overtaking:
        return candidates

    current_winner = winning_card(trick, trump)

    current_strength = _trick_strength(current_winner, lead_suit, trump)

    # Overtake whenever legally possible
    stronger_cards = [
        card
        for card in candidates
        if _trick_strength(card, lead_suit, trump) > current_strength
    ]

    if stronger_cards:
        return stronger_cards

    return candidates


BASE_STAKE = Fraction(3, 10)
HAND_SIZE = 3
TRICKS_PER_ROUND = 3
MIN_ACTIVE_PLAYERS = 2


@dataclass(frozen=True, slots=True)
class RuleConfig:
    """Immutable rule parameters, fixed before a round begins."""

    name: str
    max_exchange: int
    redeal_draw_count: int
    mandatory_overtaking: bool = True

    def __post_init__(self) -> None:
        if not 0 <= self.max_exchange < HAND_SIZE:
            raise ValueError("Invalid maximum exchange size.")
        if self.redeal_draw_count not in (HAND_SIZE, HAND_SIZE + 1):
            raise ValueError("Invalid redeal draw count.")

    @property
    def redeal_discard_count(self) -> int:
        return self.redeal_draw_count - HAND_SIZE


MODE_A = RuleConfig("mode_a", max_exchange=0, redeal_draw_count=3)
MODE_B = RuleConfig("mode_b", max_exchange=2, redeal_draw_count=4)


def _validate_table(seated_count: int, seat: int) -> None:
    if not 5 <= seated_count <= 10:
        raise ValueError("The table must have between 5 and 10 seats.")
    if not 0 <= seat < seated_count:
        raise ValueError("Invalid seat index.")


def seat_order(seated_count: int, dealer: int = 0) -> tuple[int, ...]:
    """Counterclockwise order, starting after the dealer."""
    _validate_table(seated_count, dealer)
    return tuple(
        (dealer + offset) % seated_count for offset in range(1, seated_count + 1)
    )


def next_dealer(seated_count: int, dealer: int) -> int:
    """Rotate the dealer one seat, even after a canceled round."""
    return seat_order(seated_count, dealer)[0]


def trick_order(
    seated_count: int, leader: int, active_seats: Sequence[int]
) -> tuple[int, ...]:
    """Order active players starting at the leader, skipping inactive seats."""
    _validate_table(seated_count, leader)
    active = set(active_seats)
    if (
        len(active) != len(active_seats)
        or not active.issubset(range(seated_count))
        or leader not in active
        or len(active) < MIN_ACTIVE_PLAYERS
    ):
        raise ValueError("Invalid active seats or trick leader.")
    return tuple(
        seat
        for seat in (leader, *seat_order(seated_count, leader)[:-1])
        if seat in active
    )


@dataclass(frozen=True, slots=True)
class RoundSetup:
    """Initial card zones, indexed by absolute seat.

    This is engine-only data. Policies must receive restricted decision views,
    not this object.
    """

    config: RuleConfig
    dealer: int
    hands: tuple[tuple[Card, ...], ...]
    trump_indicator: Card
    draw_pool: tuple[Card, ...]
    carryover: Fraction

    @property
    def pot(self) -> Fraction:
        """Current pot after the dealer's base stake has been added."""
        return self.carryover + BASE_STAKE

    @property
    def declaration_order(self) -> tuple[int, ...]:
        return seat_order(len(self.hands), self.dealer)


def deal_round(
    seated_count: int,
    config: RuleConfig,
    rng: Random,
    *,
    dealer: int = 0,
    carryover: Fraction = Fraction(0),
) -> RoundSetup:
    """Shuffle once and deal three cards per seat, one per circuit."""
    order = seat_order(seated_count, dealer)
    if carryover < 0:
        raise ValueError("Carryover cannot be negative.")

    deck = create_deck()
    rng.shuffle(deck)
    hands: list[list[Card]] = [[] for _ in range(seated_count)]
    for card_index in range(HAND_SIZE):
        for offset, seat in enumerate(order):
            hands[seat].append(deck[card_index * seated_count + offset])

    dealt_count = HAND_SIZE * seated_count
    return RoundSetup(
        config=config,
        dealer=dealer,
        hands=tuple(tuple(hand) for hand in hands),
        trump_indicator=deck[dealt_count],
        draw_pool=tuple(deck[dealt_count + 1 :]),
        carryover=Fraction(carryover),
    )


class CancellationReason(Enum):
    NO_DECLARER = "no_declarer"
    LONE_DECLARER_WITHDRAWS = "lone_declarer_withdraws"


def cancellation_reason(
    seated_count: int,
    declarers: Sequence[int],
    redealers: Sequence[int],
) -> CancellationReason | None:
    """Resolve cancellation after declarations and any allowed redeals."""
    _validate_table(seated_count, 0)
    declared = set(declarers)
    redealt = set(redealers)
    if (
        len(declared) != len(declarers)
        or len(redealt) != len(redealers)
        or declared & redealt
        or not (declared | redealt).issubset(range(seated_count))
    ):
        raise ValueError("Invalid declaration or redeal seats.")
    if not declared:
        if redealt:
            raise ValueError("Redeals are not offered without a declarer.")
        return CancellationReason.NO_DECLARER
    if len(declared | redealt) < MIN_ACTIVE_PLAYERS:
        return CancellationReason.LONE_DECLARER_WITHDRAWS
    return None


def first_trick_leader(seated_count: int, dealer: int, declarers: Sequence[int]) -> int:
    """Return the first player who declared, not the first active player."""
    order = seat_order(seated_count, dealer)
    cancellation_reason(seated_count, declarers, ())
    if not declarers:
        raise ValueError("A played round requires at least one declarer.")
    return next(seat for seat in order if seat in declarers)


@dataclass(frozen=True, slots=True)
class RoundSettlement:
    """Exact monetary accounting, excluding the already-paid base stake."""

    pot: Fraction
    tricks: tuple[int | None, ...]
    cancellation: CancellationReason | None
    payouts: tuple[Fraction, ...]
    penalties: tuple[Fraction, ...]
    carryover: Fraction

    @property
    def normalized_payoffs(self) -> tuple[Fraction, ...]:
        return tuple(
            (payout - penalty) / self.pot
            for payout, penalty in zip(self.payouts, self.penalties)
        )

    @property
    def next_pot(self) -> Fraction:
        return self.carryover + BASE_STAKE


def settle_round(
    pot: Fraction,
    tricks: Sequence[int | None],
    *,
    cancellation: CancellationReason | None = None,
) -> RoundSettlement:
    """Settle a played or canceled round.

    None marks a nonparticipant; zero marks an active player with no tricks.
    A canceled round must contain only nonparticipating seats.
    """
    _validate_table(len(tricks), 0)
    pot = Fraction(pot)
    if pot <= 0:
        raise ValueError("The current pot must be positive.")
    if any(
        type(count) is not int or not 0 <= count <= TRICKS_PER_ROUND
        for count in tricks
        if count is not None
    ):
        raise ValueError("Invalid trick counts.")
    active = [count for count in tricks if count is not None]
    if cancellation is not None:
        if active:
            raise ValueError("Canceled rounds cannot have active players.")
    elif len(active) < MIN_ACTIVE_PLAYERS or sum(active) != TRICKS_PER_ROUND:
        raise ValueError(
            "Played rounds require at least two active seats and 3 tricks."
        )

    payouts = tuple(
        Fraction(0) if count is None else pot * count / TRICKS_PER_ROUND
        for count in tricks
    )
    penalties = tuple(pot if count == 0 else Fraction(0) for count in tricks)
    carryover = pot if cancellation is not None else sum(penalties, Fraction(0))
    return RoundSettlement(
        pot, tuple(tricks), cancellation, payouts, penalties, carryover
    )


def deal_conditioned_round(
    seated_count: int,
    config: RuleConfig,
    rng: Random,
    *,
    evaluated_seat: int,
    known_hand: Sequence[Card],
    trump_indicator: Card,
    dealer: int = 0,
    carryover: Fraction = Fraction(0),
) -> RoundSetup:
    """Uniformly sample unknown cards given one initial hand and indicator."""
    order = seat_order(seated_count, dealer)
    _validate_table(seated_count, evaluated_seat)
    if carryover < 0:
        raise ValueError("Carryover cannot be negative.")
    fixed = (*known_hand, trump_indicator)
    deck = create_deck()
    if len(known_hand) != HAND_SIZE or len(set(fixed)) != HAND_SIZE + 1:
        raise ValueError("The fixed hand and indicator must be distinct.")
    if not set(fixed).issubset(deck):
        raise ValueError("Fixed cards must belong to the Italian deck.")
    unknown = [card for card in deck if card not in fixed]
    rng.shuffle(unknown)
    hands: list[list[Card]] = [[] for _ in range(seated_count)]
    hands[evaluated_seat] = list(known_hand)
    consumed = 0
    for _ in range(HAND_SIZE):
        for seat in order:
            if seat != evaluated_seat:
                hands[seat].append(unknown[consumed])
                consumed += 1
    return RoundSetup(
        config=config,
        dealer=dealer,
        hands=tuple(tuple(hand) for hand in hands),
        trump_indicator=trump_indicator,
        draw_pool=tuple(unknown[consumed:]),
        carryover=Fraction(carryover),
    )


def legal_exchange_sets(
    hand: Sequence[Card], max_exchange: int, drawable_count: int
) -> tuple[tuple[Card, ...], ...]:
    """Enumerate simultaneous discard sets using only current capacity."""
    if len(hand) != HAND_SIZE or len(set(hand)) != HAND_SIZE:
        raise ValueError("An exchange requires three distinct original cards.")
    if not 0 <= max_exchange < HAND_SIZE or drawable_count < 0:
        raise ValueError("Invalid exchange limits.")
    limit = min(max_exchange, drawable_count)
    return tuple(
        discard for size in range(limit + 1) for discard in combinations(hand, size)
    )
