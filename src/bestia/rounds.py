"""Round orchestration using only explicit, legal player decisions."""

from collections.abc import Callable
from dataclasses import dataclass
from enum import Enum
from fractions import Fraction

from bestia.cards import Card, create_deck
from bestia.rules import (
    HAND_SIZE,
    TRICKS_PER_ROUND,
    RoundSettlement,
    RoundSetup,
    RuleConfig,
    cancellation_reason,
    first_trick_leader,
    legal_cards,
    legal_exchange_sets,
    next_dealer,
    settle_round,
    trick_order,
    winning_card,
)

V0_SCENARIO = "v0_no_exchange_no_redeal"
V1_SCENARIO = "v1_mode_a"
V2_SCENARIO = "v2_mode_b"


class Declaration(Enum):
    PLAY = "play"
    PASS = "pass"


@dataclass(frozen=True, slots=True)
class DeclarationRecord:
    seat: int
    action: Declaration


@dataclass(frozen=True, slots=True)
class DeclarationView:
    """Information available to the player before declaring."""

    seat: int
    dealer: int
    seated_count: int
    hand: tuple[Card, ...]
    trump_indicator: Card
    pot: Fraction
    config: RuleConfig
    prior_declarations: tuple[DeclarationRecord, ...]
    scenario: str = V0_SCENARIO


@dataclass(frozen=True, slots=True)
class ExchangeRecord:
    """Public exchange size, not discarded or replacement card identities."""

    seat: int
    count: int
    draw_pool_before: int
    draw_pool_after: int


@dataclass(frozen=True, slots=True)
class ExchangeView:
    """Observable information before choosing the complete discard set."""

    seat: int
    dealer: int
    seated_count: int
    hand: tuple[Card, ...]
    trump_indicator: Card
    pot: Fraction
    config: RuleConfig
    declarations: tuple[DeclarationRecord, ...]
    prior_exchanges: tuple[ExchangeRecord, ...]
    drawable_count: int
    legal_discard_sets: tuple[tuple[Card, ...], ...]
    scenario: str = V2_SCENARIO


class RedealAction(Enum):
    FOLD = "fold"
    REQUEST = "request"


class RedealOutcome(Enum):
    FOLDED = "folded"
    ACCEPTED = "accepted"
    UNAVAILABLE = "unavailable"


@dataclass(frozen=True, slots=True)
class RedealRecord:
    """Public outcome; no replacement cards are revealed."""

    seat: int
    outcome: RedealOutcome
    draw_pool_before: int
    draw_pool_after: int


@dataclass(frozen=True, slots=True)
class RedealView:
    """Observable information before committing to a fresh hand."""

    seat: int
    dealer: int
    seated_count: int
    hand: tuple[Card, ...]
    trump_indicator: Card
    pot: Fraction
    config: RuleConfig
    declarations: tuple[DeclarationRecord, ...]
    prior_redeals: tuple[RedealRecord, ...]
    drawable_count: int
    legal_actions: tuple[RedealAction, ...] = (RedealAction.FOLD, RedealAction.REQUEST)
    scenario: str = V1_SCENARIO
    exchanges: tuple[ExchangeRecord, ...] = ()


@dataclass(frozen=True, slots=True)
class RedealDiscardView:
    """Private four-card hand revealed only after an accepted redeal."""

    seat: int
    dealer: int
    seated_count: int
    hand: tuple[Card, ...]
    original_hand: tuple[Card, ...]
    trump_indicator: Card
    pot: Fraction
    config: RuleConfig
    declarations: tuple[DeclarationRecord, ...]
    exchanges: tuple[ExchangeRecord, ...]
    redeals: tuple[RedealRecord, ...]
    drawable_count: int
    scenario: str = V2_SCENARIO


@dataclass(frozen=True, slots=True)
class CardPlay:
    seat: int
    card: Card


@dataclass(frozen=True, slots=True)
class TrickResult:
    plays: tuple[CardPlay, ...]
    winner: int


@dataclass(frozen=True, slots=True)
class PlayView:
    """Information available to an active player before playing a card."""

    seat: int
    dealer: int
    seated_count: int
    hand: tuple[Card, ...]
    trump_indicator: Card
    pot: Fraction
    config: RuleConfig
    declarations: tuple[DeclarationRecord, ...]
    active_seats: tuple[int, ...]
    completed_tricks: tuple[TrickResult, ...]
    current_trick: tuple[CardPlay, ...]
    legal_cards: tuple[Card, ...]
    scenario: str = V0_SCENARIO
    redeals: tuple[RedealRecord, ...] = ()
    original_hand: tuple[Card, ...] = ()
    drawable_count: int = 0
    exchanges: tuple[ExchangeRecord, ...] = ()
    own_discarded_cards: tuple[Card, ...] = ()


DeclarationPolicy = Callable[[DeclarationView], Declaration]
ExchangePolicy = Callable[[ExchangeView], tuple[Card, ...]]
RedealPolicy = Callable[[RedealView], RedealAction]
RedealDiscardPolicy = Callable[[RedealDiscardView], Card]
CardPlayPolicy = Callable[[PlayView], Card]


@dataclass(frozen=True, slots=True)
class RoundResult:
    """Engine-only resolved outcome, including canceled rounds."""

    config: RuleConfig
    dealer: int
    declarations: tuple[DeclarationRecord, ...]
    active_seats: tuple[int, ...]
    tricks: tuple[TrickResult, ...]
    remaining_hands: tuple[tuple[Card, ...], ...]
    draw_pool: tuple[Card, ...]
    trump_indicator: Card
    settlement: RoundSettlement
    scenario: str
    redeals: tuple[RedealRecord, ...] = ()
    discarded_cards: tuple[Card, ...] = ()
    exchanges: tuple[ExchangeRecord, ...] = ()

    @property
    def exchanged_cards(self) -> int:
        return sum(record.count for record in self.exchanges)

    @property
    def requested_redeals(self) -> int:
        # Unavailable opportunities do not reveal hypothetical intent.
        return self.accepted_redeals

    @property
    def accepted_redeals(self) -> int:
        return sum(record.outcome is RedealOutcome.ACCEPTED for record in self.redeals)

    @property
    def unavailable_redeals(self) -> int:
        return sum(
            record.outcome is RedealOutcome.UNAVAILABLE for record in self.redeals
        )

    @property
    def capacity_denied_redeals(self) -> int:
        # Requests are offered only when legal; no denied intent is observed.
        return 0

    @property
    def next_dealer(self) -> int:
        return next_dealer(len(self.remaining_hands), self.dealer)


def _validate_setup(setup: RoundSetup) -> None:
    # Validate manually assembled setups as well as randomized deals.
    if setup.carryover < 0:
        raise ValueError("Carryover cannot be negative.")
    if any(len(hand) != HAND_SIZE for hand in setup.hands):
        raise ValueError("Every initial hand must have three cards.")
    cards = (
        *(card for hand in setup.hands for card in hand),
        setup.trump_indicator,
        *setup.draw_pool,
    )
    if len(cards) != 40 or set(cards) != set(create_deck()):
        raise ValueError("The initial card zones must partition the deck.")


def _collect_declarations(
    setup: RoundSetup, declare: DeclarationPolicy, scenario: str
) -> tuple[DeclarationRecord, ...]:
    history: list[DeclarationRecord] = []
    for seat in setup.declaration_order:
        view = DeclarationView(
            seat=seat,
            dealer=setup.dealer,
            seated_count=len(setup.hands),
            hand=setup.hands[seat],
            trump_indicator=setup.trump_indicator,
            pot=setup.pot,
            config=setup.config,
            prior_declarations=tuple(history),
            scenario=scenario,
        )
        action = declare(view)
        if not isinstance(action, Declaration):
            raise TypeError(f"Invalid declaration by seat {seat}.")
        history.append(DeclarationRecord(seat, action))
    return tuple(history)


def _resolve_exchanges(
    setup: RoundSetup,
    hands: list[list[Card]],
    draw_pool: list[Card],
    declarations: tuple[DeclarationRecord, ...],
    exchange: ExchangePolicy,
    discarded_by_seat: list[list[Card]],
) -> tuple[tuple[ExchangeRecord, ...], tuple[Card, ...]]:
    """Resolve each declarer's complete exchange before the next decision."""
    history: list[ExchangeRecord] = []
    discarded: list[Card] = []
    for declaration in declarations:
        if declaration.action is not Declaration.PLAY:
            continue
        seat = declaration.seat
        hand = tuple(hands[seat])
        before = len(draw_pool)
        options = legal_exchange_sets(hand, setup.config.max_exchange, before)
        view = ExchangeView(
            seat=seat,
            dealer=setup.dealer,
            seated_count=len(hands),
            hand=hand,
            trump_indicator=setup.trump_indicator,
            pot=setup.pot,
            config=setup.config,
            declarations=declarations,
            prior_exchanges=tuple(history),
            drawable_count=before,
            legal_discard_sets=options,
        )
        chosen = exchange(view)
        if not isinstance(chosen, tuple):
            raise TypeError("Exchange policy must return a tuple of cards.")
        # Discard sets are unordered; reject duplicates and all illegal sets.
        if len(set(chosen)) != len(chosen) or not any(
            set(chosen) == set(option) for option in options
        ):
            raise ValueError(f"Illegal exchange selected by seat {seat}.")
        count = len(chosen)
        discarded.extend(chosen)
        discarded_by_seat[seat].extend(chosen)
        hands[seat] = [card for card in hand if card not in chosen] + draw_pool[:count]
        del draw_pool[:count]
        history.append(ExchangeRecord(seat, count, before, len(draw_pool)))
    return tuple(history), tuple(discarded)


def _resolve_redeals(
    setup: RoundSetup,
    hands: list[list[Card]],
    draw_pool: list[Card],
    declarations: tuple[DeclarationRecord, ...],
    redeal: RedealPolicy,
    *,
    scenario: str,
    exchanges: tuple[ExchangeRecord, ...],
    discard: RedealDiscardPolicy | None,
    discarded_by_seat: list[list[Card]],
) -> tuple[tuple[RedealRecord, ...], tuple[Card, ...]]:
    """Offer legal requests in declaration order, never recycling cards."""
    history: list[RedealRecord] = []
    discarded: list[Card] = []
    for declaration in declarations:
        if declaration.action is Declaration.PLAY:
            continue
        seat = declaration.seat
        before = len(draw_pool)
        if before < setup.config.redeal_draw_count:
            history.append(
                RedealRecord(seat, RedealOutcome.UNAVAILABLE, before, before)
            )
            continue
        view = RedealView(
            seat=seat,
            dealer=setup.dealer,
            seated_count=len(hands),
            hand=tuple(hands[seat]),
            trump_indicator=setup.trump_indicator,
            pot=setup.pot,
            config=setup.config,
            declarations=declarations,
            prior_redeals=tuple(history),
            drawable_count=before,
            scenario=scenario,
            exchanges=exchanges,
        )
        decision = redeal(view)
        if not isinstance(decision, RedealAction):
            raise TypeError(f"Invalid redeal decision by seat {seat}.")
        if decision is RedealAction.FOLD:
            history.append(RedealRecord(seat, RedealOutcome.FOLDED, before, before))
            continue

        discarded.extend(hands[seat])
        discarded_by_seat[seat].extend(hands[seat])
        count = setup.config.redeal_draw_count
        hands[seat] = draw_pool[:count]
        del draw_pool[:count]
        history.append(
            RedealRecord(seat, RedealOutcome.ACCEPTED, before, len(draw_pool))
        )

        if setup.config.redeal_discard_count:
            if discard is None:
                raise ValueError("A four-card redeal requires a discard policy.")
            discard_view = RedealDiscardView(
                seat=seat,
                dealer=setup.dealer,
                seated_count=len(hands),
                hand=tuple(hands[seat]),
                original_hand=setup.hands[seat],
                trump_indicator=setup.trump_indicator,
                pot=setup.pot,
                config=setup.config,
                declarations=declarations,
                exchanges=exchanges,
                redeals=tuple(history),
                drawable_count=len(draw_pool),
                scenario=scenario,
            )
            card = discard(discard_view)
            if card not in hands[seat]:
                raise ValueError(f"Illegal redeal discard selected by seat {seat}.")
            hands[seat].remove(card)
            discarded.append(card)
            discarded_by_seat[seat].append(card)
    return tuple(history), tuple(discarded)


def _play_tricks(
    setup: RoundSetup,
    hands: list[list[Card]],
    declarations: tuple[DeclarationRecord, ...],
    active_seats: tuple[int, ...],
    leader: int,
    play: CardPlayPolicy,
    *,
    scenario: str,
    redeals: tuple[RedealRecord, ...],
    drawable_count: int,
    exchanges: tuple[ExchangeRecord, ...],
    discarded_by_seat: list[list[Card]],
) -> tuple[TrickResult, ...]:
    completed: list[TrickResult] = []
    for trick_index in range(TRICKS_PER_ROUND):
        current: list[CardPlay] = []
        for seat in trick_order(len(hands), leader, active_seats):
            hand = tuple(hands[seat])
            legal = tuple(
                legal_cards(
                    hand,
                    [record.card for record in current],
                    setup.trump_indicator,
                    force_top_trump=trick_index == 0,
                    mandatory_overtaking=setup.config.mandatory_overtaking,
                )
            )
            view = PlayView(
                seat=seat,
                dealer=setup.dealer,
                seated_count=len(hands),
                hand=hand,
                trump_indicator=setup.trump_indicator,
                pot=setup.pot,
                config=setup.config,
                declarations=declarations,
                active_seats=active_seats,
                completed_tricks=tuple(completed),
                current_trick=tuple(current),
                legal_cards=legal,
                scenario=scenario,
                redeals=redeals,
                original_hand=setup.hands[seat],
                drawable_count=drawable_count,
                exchanges=exchanges,
                own_discarded_cards=tuple(discarded_by_seat[seat]),
            )
            card = play(view)
            if card not in legal:
                raise ValueError(f"Illegal card selected by seat {seat}: {card!r}")
            hands[seat].remove(card)
            current.append(CardPlay(seat, card))
        winner_card = winning_card(
            [record.card for record in current], setup.trump_indicator.suit
        )
        leader = next(record.seat for record in current if record.card == winner_card)
        completed.append(TrickResult(tuple(current), leader))
    return tuple(completed)


def play_v0_round(
    setup: RoundSetup,
    declare: DeclarationPolicy,
    play: CardPlayPolicy,
) -> RoundResult:
    """Run the reduced V0 scenario, without exchanges or redeals in either mode.

    The engine validates all policy decisions rather than silently correcting
    them. No policy receives the setup, other hands, or the draw pool.
    """
    return _run_round(setup, declare, play, scenario=V0_SCENARIO, redeal=None)


def play_mode_a_round(
    setup: RoundSetup,
    declare: DeclarationPolicy,
    play: CardPlayPolicy,
    *,
    redeal: RedealPolicy,
) -> RoundResult:
    """Run full Mode A, requiring an explicit voluntary redeal policy."""
    if setup.config.max_exchange != 0 or setup.config.redeal_draw_count != HAND_SIZE:
        raise ValueError("This engine entry point requires Mode A draw rules.")
    if not callable(redeal):
        raise TypeError("An explicit redeal policy is required.")
    return _run_round(setup, declare, play, scenario=V1_SCENARIO, redeal=redeal)


def play_mode_b_round(
    setup: RoundSetup,
    declare: DeclarationPolicy,
    play: CardPlayPolicy,
    *,
    exchange: ExchangePolicy,
    redeal: RedealPolicy,
    discard: RedealDiscardPolicy,
) -> RoundResult:
    """Run full Mode B, with exchanges before four-card redeals."""
    if setup.config.redeal_draw_count != HAND_SIZE + 1:
        raise ValueError("This engine entry point requires Mode B draw rules.")
    if not all(callable(policy) for policy in (exchange, redeal, discard)):
        raise TypeError("Exchange, redeal, and discard policies are required.")
    return _run_round(
        setup,
        declare,
        play,
        scenario=V2_SCENARIO,
        exchange=exchange,
        redeal=redeal,
        discard=discard,
    )


def _run_round(
    setup: RoundSetup,
    declare: DeclarationPolicy,
    play: CardPlayPolicy,
    *,
    scenario: str,
    redeal: RedealPolicy | None,
    exchange: ExchangePolicy | None = None,
    discard: RedealDiscardPolicy | None = None,
) -> RoundResult:
    _validate_setup(setup)
    declarations = _collect_declarations(setup, declare, scenario)
    declarers = tuple(
        record.seat for record in declarations if record.action is Declaration.PLAY
    )
    hands = [list(hand) for hand in setup.hands]
    draw_pool = list(setup.draw_pool)
    exchanges: tuple[ExchangeRecord, ...] = ()
    redeals: tuple[RedealRecord, ...] = ()
    discarded: tuple[Card, ...] = ()
    discarded_by_seat: list[list[Card]] = [[] for _ in hands]
    if declarers and exchange is not None and setup.config.max_exchange > 0:
        exchanges, discarded = _resolve_exchanges(
            setup, hands, draw_pool, declarations, exchange, discarded_by_seat
        )
    if declarers and redeal is not None:
        redeals, redeal_discards = _resolve_redeals(
            setup,
            hands,
            draw_pool,
            declarations,
            redeal,
            scenario=scenario,
            exchanges=exchanges,
            discard=discard,
            discarded_by_seat=discarded_by_seat,
        )
        discarded += redeal_discards
    redealers = tuple(
        record.seat for record in redeals if record.outcome is RedealOutcome.ACCEPTED
    )
    cancellation = cancellation_reason(len(setup.hands), declarers, redealers)
    counts: list[int | None] = [None] * len(hands)
    active_seats: tuple[int, ...] = ()
    tricks: tuple[TrickResult, ...] = ()
    if cancellation is None:
        participating = set(declarers) | set(redealers)
        active_seats = tuple(
            seat for seat in setup.declaration_order if seat in participating
        )
        leader = first_trick_leader(len(hands), setup.dealer, declarers)
        tricks = _play_tricks(
            setup,
            hands,
            declarations,
            active_seats,
            leader,
            play,
            scenario=scenario,
            redeals=redeals,
            drawable_count=len(draw_pool),
            exchanges=exchanges,
            discarded_by_seat=discarded_by_seat,
        )
        for seat in active_seats:
            counts[seat] = 0
        for trick in tricks:
            count = counts[trick.winner]
            assert count is not None
            counts[trick.winner] = count + 1

    return RoundResult(
        config=setup.config,
        dealer=setup.dealer,
        declarations=declarations,
        active_seats=active_seats,
        tricks=tricks,
        remaining_hands=tuple(tuple(hand) for hand in hands),
        draw_pool=tuple(draw_pool),
        trump_indicator=setup.trump_indicator,
        settlement=settle_round(setup.pot, counts, cancellation=cancellation),
        scenario=scenario,
        redeals=redeals,
        discarded_cards=discarded,
        exchanges=exchanges,
    )
