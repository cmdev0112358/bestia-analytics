"""Reproducible, paired comparisons of pre-declaration decision policies."""

from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from itertools import combinations
from math import sqrt
from random import Random
from statistics import mean, stdev
from typing import Protocol

from bestia.cards import Card, Rank
from bestia.metrics import Estimate, TrialSummary, summarize_trials
from bestia.rounds import (
    Declaration,
    DeclarationView,
    ExchangeView,
    RedealAction,
    RedealDiscardPolicy,
    RedealDiscardView,
    RedealView,
    RoundResult,
    play_mode_a_round,
    play_mode_b_round,
)
from bestia.rules import MODE_A, MODE_B, RuleConfig, deal_conditioned_round
from bestia.strategies import (
    baseline_card_play,
    baseline_declaration,
    baseline_exchange,
    baseline_redeal_discard,
    exchange_below,
    fixed_exchange,
    keep_all_cards,
)


@dataclass(frozen=True, slots=True)
class Opponents:
    """Explicit sensitivity assumptions; probability is per eligible seat."""

    declaration: str
    redeal_probability: float
    exchange_threshold: Rank = Rank.FANTE

    def __post_init__(self) -> None:
        if self.declaration not in ("baseline", "tight", "loose", "public_aware"):
            raise ValueError("Unknown opponent declaration profile.")
        if not 0 <= self.redeal_probability <= 1:
            raise ValueError("Redeal probability must be between zero and one.")

    def declare(self, view: DeclarationView) -> Declaration:
        trump = view.trump_indicator.suit
        if self.declaration == "baseline":
            return baseline_declaration(view)
        if self.declaration == "tight":
            enter = any(
                card.suit == trump and card.rank >= Rank.FANTE
                for card in view.hand
            )
        elif self.declaration == "loose":
            enter = any(
                card.suit == trump or card.rank >= Rank.TRE for card in view.hand
            )
        else:
            prior_count = sum(
                record.action is Declaration.PLAY
                for record in view.prior_declarations
            )
            if prior_count < 2:
                return baseline_declaration(view)
            enter = sum(card.suit == trump for card in view.hand) >= 2 or any(
                card.suit == trump and card.rank >= Rank.TRE
                for card in view.hand
            )
        return Declaration.PLAY if enter else Declaration.PASS


@dataclass(frozen=True, slots=True)
class Action:
    """Complete pre-declaration policy, not a later conditional decision."""

    name: str
    discard_set: tuple[Card, ...] = ()

    def __post_init__(self) -> None:
        if self.name not in (
            "fold", "pass_redeal", "declare_keep", "declare_baseline", "declare_fixed"
        ):
            raise ValueError("Unknown evaluated action.")
        if self.name != "declare_fixed" and self.discard_set:
            raise ValueError("Only a fixed exchange can specify discard cards.")
        if self.name == "declare_fixed" and (
            not 1 <= len(self.discard_set) <= 2
            or len(set(self.discard_set)) != len(self.discard_set)
        ):
            raise ValueError("Fixed exchange requires one or two distinct cards.")

    @property
    def label(self) -> str:
        if self.name != "declare_fixed":
            return self.name
        return self.name + ":" + "+".join(
            sorted(card_label(card) for card in self.discard_set)
        )


@dataclass(frozen=True, slots=True)
class Arm:
    rules: RuleConfig
    opponents: Opponents
    action: Action

    def __post_init__(self) -> None:
        if self.rules.redeal_draw_count == 3 and self.rules.max_exchange != 0:
            raise ValueError("Three-card redeals require no exchanges.")
        if self.rules.max_exchange == 0 and self.action.name in (
            "declare_baseline", "declare_fixed"
        ):
            raise ValueError("Exchange policy requires a mode allowing exchanges.")
        if len(self.action.discard_set) > self.rules.max_exchange:
            raise ValueError("Fixed exchange exceeds configured maximum.")

    @property
    def label(self) -> str:
        profile = self.opponents
        return (
            f"{self.rules.name}[{self.rules.max_exchange},"
            f"{self.rules.redeal_draw_count},{self.rules.mandatory_overtaking}]/"
            f"{profile.declaration}/redeal={profile.redeal_probability}/"
            f"below={profile.exchange_threshold.name}/{self.action.label}"
        )


@dataclass(frozen=True, slots=True)
class Experiment:
    seated_count: int
    evaluated_seat: int
    hand: tuple[Card, ...]
    indicator: Card
    trials: int
    seed: int
    dealer: int = 0

    def __post_init__(self) -> None:
        if not 5 <= self.seated_count <= 10:
            raise ValueError("Table must contain five to ten seats.")
        if not all(
            0 <= seat < self.seated_count
            for seat in (self.evaluated_seat, self.dealer)
        ):
            raise ValueError("Invalid seat.")
        if len(self.hand) != 3 or len({*self.hand, self.indicator}) != 4:
            raise ValueError("Hand and indicator must have four distinct cards.")
        if self.trials < 1:
            raise ValueError("At least one trial is required.")


@dataclass(frozen=True, slots=True)
class ArmResult:
    arm: Arm
    summary: TrialSummary
    payoffs: tuple[float, ...]
    restricted_exchanges: int
    evaluated_restricted_exchanges: int
    fixed_exchange_fallbacks: int


@dataclass(frozen=True, slots=True)
class Comparison:
    left: str
    right: str
    delta: Estimate


def card_label(card: Card) -> str:
    return f"{card.rank.name.lower()}_{card.suit.value}"


class TrialContext(Protocol):
    """Common read-only context for fixed-hand and class simulations."""

    @property
    def seated_count(self) -> int: ...
    @property
    def evaluated_seat(self) -> int: ...
    @property
    def dealer(self) -> int: ...
    @property
    def seed(self) -> int: ...


def policy_trials(
    experiment: TrialContext,
    arm: Arm,
    initial_states: Iterable[tuple[Sequence[Card], Card]],
    *,
    opponent_discard: RedealDiscardPolicy = baseline_redeal_discard,
) -> Iterator[RoundResult]:
    """Restart identical independent RNG streams for every arm.

    Deals and per-seat redeal uniforms are identical by trial index, not
    shifted by a different number or order of eligible policy calls.
    """
    deal_rng = Random(experiment.seed)
    decision_rng = Random(experiment.seed ^ 0xD1B54A32D192ED03)
    seat = experiment.evaluated_seat
    action = arm.action
    opponent_exchange = exchange_below(arm.opponents.exchange_threshold)
    evaluated_exchange = (
        fixed_exchange(action.discard_set, fallback=keep_all_cards)
        if action.name == "declare_fixed" else
        baseline_exchange if action.name == "declare_baseline" else keep_all_cards
    )

    def declare(view: DeclarationView) -> Declaration:
        if view.seat == seat:
            return (
                Declaration.PLAY if action.name.startswith("declare_")
                else Declaration.PASS
            )
        return arm.opponents.declare(view)

    def exchange(view: ExchangeView) -> tuple[Card, ...]:
        return (
            evaluated_exchange(view) if view.seat == seat
            else opponent_exchange(view)
        )

    def discard(view: RedealDiscardView) -> Card:
        if view.seat == seat:
            return baseline_redeal_discard(view)
        return opponent_discard(view)

    for hand, indicator in initial_states:
        uniforms = tuple(decision_rng.random() for _ in range(experiment.seated_count))

        def redeal(
            view: RedealView, uniforms: tuple[float, ...] = uniforms
        ) -> RedealAction:
            enter = (
                action.name == "pass_redeal" if view.seat == seat
                else uniforms[view.seat] < arm.opponents.redeal_probability
            )
            return RedealAction.REQUEST if enter else RedealAction.FOLD

        setup = deal_conditioned_round(
            experiment.seated_count, arm.rules, deal_rng,
            evaluated_seat=seat, known_hand=hand,
            trump_indicator=indicator, dealer=experiment.dealer,
        )
        if arm.rules.redeal_draw_count == 3:
            yield play_mode_a_round(setup, declare, baseline_card_play, redeal=redeal)
        else:
            yield play_mode_b_round(
                setup, declare, baseline_card_play, redeal=redeal,
                exchange=exchange, discard=discard,
            )


def _trials(experiment: Experiment, arm: Arm) -> Iterator[RoundResult]:
    states = ((experiment.hand, experiment.indicator) for _ in range(experiment.trials))
    return policy_trials(experiment, arm, states)


def run_arm(experiment: Experiment, arm: Arm) -> ArmResult:
    """Summarize every resolved trial; a genuine error aborts the experiment."""
    if not set(arm.action.discard_set).issubset(experiment.hand):
        raise ValueError("Fixed discards must belong to the initial hand.")
    return summarize_arm(_trials(experiment, arm), arm, experiment.evaluated_seat)


def summarize_arm(
    trials: Iterable[RoundResult], arm: Arm, evaluated_seat: int,
) -> ArmResult:
    """Collect results without retaining full round histories."""
    payoffs: list[float] = []
    restricted = evaluated_restricted = fallbacks = 0

    def observe() -> Iterator[RoundResult]:
        nonlocal restricted, evaluated_restricted, fallbacks
        for result in trials:
            payoffs.append(float(
                result.settlement.normalized_payoffs[evaluated_seat]
            ))
            for record in result.exchanges:
                limited = record.draw_pool_before < arm.rules.max_exchange
                restricted += limited
                if record.seat == evaluated_seat:
                    evaluated_restricted += limited
                    fallbacks += (
                        arm.action.name == "declare_fixed"
                        and record.draw_pool_before < len(arm.action.discard_set)
                    )
            yield result

    summary = summarize_trials(observe(), evaluated_seat)
    return ArmResult(
        arm, summary, tuple(payoffs), restricted, evaluated_restricted, fallbacks
    )


def compare(
    experiment: Experiment, arms: tuple[Arm, ...]
) -> tuple[tuple[ArmResult, ...], tuple[Comparison, ...]]:
    """Compare arms within one exact conditioning and trial-alignment context."""
    if not arms or len({arm.label for arm in arms}) != len(arms):
        raise ValueError("Provide nonempty arms with unique labels.")
    results = tuple(run_arm(experiment, arm) for arm in arms)
    return results, paired_comparisons(results)


def paired_comparisons(results: tuple[ArmResult, ...]) -> tuple[Comparison, ...]:
    """Use only with arms sharing the same ordered underlying trials."""
    pairs = []
    for left, right in combinations(results, 2):
        differences = [
            a - b for a, b in zip(left.payoffs, right.payoffs, strict=True)
        ]
        size = len(differences)
        estimate = Estimate(
            mean(differences),
            stdev(differences) / sqrt(size) if size > 1 else None,
            size,
        )
        pairs.append(Comparison(left.arm.label, right.arm.label, estimate))
    return tuple(pairs)


def standard_arms(opponents: Opponents) -> tuple[Arm, ...]:
    """Both modes, with matched actions plus each feasible Mode B exchange."""
    names = ("fold", "pass_redeal", "declare_keep")
    return (
        *(Arm(MODE_A, opponents, Action(name)) for name in names),
        *(Arm(MODE_B, opponents, Action(name)) for name in names),
        Arm(MODE_B, opponents, Action("declare_baseline")),
    )


def fixed_exchange_arms(arm: Arm, hand: tuple[Card, ...]) -> tuple[Arm, ...]:
    """Enumerate all fixed discard sets with explicit keep-all fallback."""
    return (
        replace(arm, action=Action("declare_keep")),
        *(
            replace(arm, action=Action("declare_fixed", discard))
            for size in range(1, arm.rules.max_exchange + 1)
            for discard in combinations(hand, size)
        ),
    )
