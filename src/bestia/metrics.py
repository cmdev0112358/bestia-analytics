"""Participation-aware statistics for independent, resolved round trials."""

from collections.abc import Iterable
from dataclasses import dataclass
from math import sqrt
from statistics import mean, stdev

from bestia.rounds import RedealOutcome, RoundResult
from bestia.rules import CancellationReason, RuleConfig


@dataclass(frozen=True, slots=True)
class Estimate:
    value: float | None
    standard_error: float | None
    sample_size: int

    @property
    def boundary_or_sparse(self) -> bool:
        """Flag undefined or zero-SE cases; zero SE does not imply certainty."""
        return self.sample_size <= 1 or self.standard_error in (None, 0)


@dataclass(frozen=True, slots=True)
class TrialSummary:
    config: RuleConfig
    scenario: str
    seated_count: int
    dealer: int
    evaluated_seat: int
    trial_count: int
    active_count: int
    nonparticipation_count: int
    no_declarer_count: int
    lone_declarer_count: int
    requested_redeals: int
    accepted_redeals: int
    unavailable_redeals: int
    capacity_denied_redeals: int
    evaluated_unavailable_count: int
    exchanged_cards: int
    exchange_size_counts: tuple[int, int, int]
    evaluated_exchange_sizes: tuple[int, int, int]
    active_player_counts: tuple[int, ...]
    remaining_draw_pool: Estimate
    q: Estimate
    n_all: Estimate
    p_bestia: Estimate
    ev: Estimate
    n: Estimate
    p0: Estimate
    ev_active: Estimate


def _mean(values: list[float]) -> Estimate:
    count = len(values)
    if not count:
        return Estimate(None, None, 0)
    se = stdev(values) / sqrt(count) if count > 1 else None
    return Estimate(mean(values), se, count)


def _proportion(values: list[float]) -> Estimate:
    count = len(values)
    if not count:
        return Estimate(None, None, 0)
    p = mean(values)
    return Estimate(p, sqrt(p * (1 - p) / count), count)


def summarize_trials(
    results: Iterable[RoundResult], evaluated_seat: int
) -> TrialSummary:
    """Summarize IID resolved trials of one fixed scenario and seat context.

    The caller is responsible for a common decision policy and conditioning
    (e.g. the same known initial hand). Errors are not silently omitted.
    """
    all_tricks: list[float] = []
    participation: list[float] = []
    penalties: list[float] = []
    payoffs: list[float] = []
    active_tricks: list[float] = []
    active_penalties: list[float] = []
    active_payoffs: list[float] = []
    context: tuple[RuleConfig, str, int, int] | None = None
    no_declarer = lone_declarer = requested = accepted = unavailable = denied = 0
    evaluated_unavailable = 0
    exchanged = 0
    exchange_sizes = [0, 0, 0]
    evaluated_exchange_sizes = [0, 0, 0]
    active_player_counts = [0] * 11
    drawable_counts: list[float] = []

    for result in results:
        settlement = result.settlement
        current = (
            result.config,
            result.scenario,
            len(settlement.tricks),
            result.dealer,
        )
        if context is None:
            context = current
            if not 0 <= evaluated_seat < current[2]:
                raise ValueError("Invalid evaluated seat.")
        elif current != context:
            raise ValueError(
                "Trials must use the same mode, scenario, and table context."
            )

        count = settlement.tricks[evaluated_seat]
        active = count is not None
        tricks = float(count or 0)
        penalty = float(active and count == 0)
        payoff = float(settlement.normalized_payoffs[evaluated_seat])
        participation.append(float(active))
        all_tricks.append(tricks)
        penalties.append(penalty)
        payoffs.append(payoff)
        if active:
            active_tricks.append(tricks)
            active_penalties.append(penalty)
            active_payoffs.append(payoff)

        no_declarer += settlement.cancellation is CancellationReason.NO_DECLARER
        lone_declarer += (
            settlement.cancellation is CancellationReason.LONE_DECLARER_WITHDRAWS
        )
        requested += result.requested_redeals
        accepted += result.accepted_redeals
        unavailable += result.unavailable_redeals
        denied += result.capacity_denied_redeals
        exchanged += result.exchanged_cards
        active_player_counts[len(result.active_seats)] += 1
        drawable_counts.append(float(len(result.draw_pool)))
        for record in result.exchanges:
            exchange_sizes[record.count] += 1
            if record.seat == evaluated_seat:
                evaluated_exchange_sizes[record.count] += 1
        evaluated_unavailable += any(
            record.seat == evaluated_seat
            and record.outcome is RedealOutcome.UNAVAILABLE
            for record in result.redeals
        )

    if context is None:
        raise ValueError("At least one resolved trial is required.")
    config, scenario, seated_count, dealer = context
    return TrialSummary(
        config=config,
        scenario=scenario,
        seated_count=seated_count,
        dealer=dealer,
        evaluated_seat=evaluated_seat,
        trial_count=len(payoffs),
        active_count=len(active_payoffs),
        nonparticipation_count=len(payoffs) - len(active_payoffs),
        no_declarer_count=no_declarer,
        lone_declarer_count=lone_declarer,
        requested_redeals=requested,
        accepted_redeals=accepted,
        unavailable_redeals=unavailable,
        capacity_denied_redeals=denied,
        evaluated_unavailable_count=evaluated_unavailable,
        exchanged_cards=exchanged,
        exchange_size_counts=(exchange_sizes[0], exchange_sizes[1], exchange_sizes[2]),
        evaluated_exchange_sizes=(
            evaluated_exchange_sizes[0],
            evaluated_exchange_sizes[1],
            evaluated_exchange_sizes[2],
        ),
        active_player_counts=tuple(active_player_counts[: seated_count + 1]),
        remaining_draw_pool=_mean(drawable_counts),
        q=_proportion(participation),
        n_all=_mean(all_tricks),
        p_bestia=_proportion(penalties),
        ev=_mean(payoffs),
        n=_mean(active_tricks),
        p0=_proportion(active_penalties),
        ev_active=_mean(active_payoffs),
    )
