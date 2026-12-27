"""Sample matched deals without reading files or selecting strategies."""

import json
from collections import Counter
from dataclasses import dataclass, replace
from functools import cache
from hashlib import sha256
from random import Random

from bestia.cards import Card
from bestia.class_experiments import ClassPopulation
from bestia.estimates import empty, record
from bestia.hand_classes import HandClass
from bestia.policies import Behavior, Decisions, label, plans, resolve
from bestia.rounds import Declaration, RoundResult
from bestia.rules import MODE_A, MODE_B, deal_conditioned_round

BLOCK = 64
population = cache(ClassPopulation)


def encode(data: object) -> str:
    return json.dumps(data, allow_nan=False, separators=(",", ":"))


def digest(data: object) -> str:
    return sha256(encode(data).encode()).hexdigest()


@dataclass(frozen=True)
class Context:
    table: int
    dealer: int
    position: int
    profile: str
    key: HandClass
    count: int
    fixed: tuple[Card, ...]
    styles: tuple[str, ...]
    call_shift: float
    redeal_shift: float
    plays: tuple[str, ...]
    opponent_plays: tuple[str, ...] = ()

    @property
    def seat(self) -> int:
        return (self.position + self.dealer) % self.table


@dataclass(frozen=True)
class Batch:
    context: Context
    seed: int
    stage: str
    index: int
    size: int

    def stream(self, kind: str, seat: int | None = None) -> Random:
        c = self.context
        # The trial address is (block index, offset). Profiles share the same shocks.
        return Random(
            digest(
                [
                    self.seed,
                    self.stage,
                    c.table,
                    c.dealer,
                    c.seat,
                    c.key.label,
                    label(c.fixed),
                    self.index,
                    kind,
                    seat,
                ]
            )
        )


def observe(result: RoundResult, decisions: Decisions) -> tuple[int, Counter]:
    seat = decisions.seat
    t = result.settlement.tricks[seat] if seat in result.active_seats else None
    # Nonparticipants receive zero. Active zero tricks cost the whole pot.
    payoff = 0 if t is None else (t if t > 0 else -3)
    if 3 * result.settlement.normalized_payoffs[seat] != payoff:
        raise ArithmeticError("Settlement mismatch")
    events = Counter(
        [f"active_count:{len(result.active_seats)}", f"pool:{len(result.draw_pool)}"]
    )
    if t is not None:
        events[f"t{t}"] += 1
    if result.tricks:
        events[f"leader:{result.tricks[0].plays[0].seat}"] += 1
    else:
        events[result.settlement.cancellation.value] += 1
    events.update(f"seat:{s}" for s in result.active_seats)
    declared = [r.seat for r in result.declarations if r.action is Declaration.PLAY]
    events[f"declarers:{len(declared)}"] += 1
    if declared:
        events[f"first:{declared[0]}"] += 1
    for x in result.exchanges:
        events[f"exchange:{x.seat}:{x.count}"] += 1
        if x.draw_pool_before < 2:
            events[f"limited:{x.seat}"] += 1
        if x.seat == seat:
            events["discard:" + (label(decisions.discarded) or "keep")] += 1
            if x.count:
                events["changed"] += 1
            if decisions.fallback:
                events["fallback"] += 1
    for r in result.redeals:
        events[f"redeal:{r.seat}:{r.outcome.value}"] += 1
        if r.seat == seat:
            events[r.outcome.value] += 1
    return payoff, events


def simulate(batch: Batch) -> dict:
    c = batch.context
    cards, deals = batch.stream("cards"), batch.stream("deals")
    calls = [batch.stream("call", s) for s in range(c.table)]
    draws = [batch.stream("redeal", s) for s in range(c.table)]
    buckets = {"A": {}, "B": {}}
    arms = {mode: plans(mode, c.fixed, c.plays) for mode in buckets}
    for _ in range(batch.size):
        hand, indicator = (
            (c.fixed[:3], c.fixed[3]) if c.fixed else population().sample(c.key, cards)
        )
        base = deal_conditioned_round(
            c.table,
            MODE_A,
            deals,
            evaluated_seat=c.seat,
            known_hand=hand,
            trump_indicator=indicator,
            dealer=c.dealer,
        )
        behavior = Behavior(
            c.profile,
            c.styles,
            c.call_shift,
            c.redeal_shift,
            tuple(r.random() for r in calls),
            tuple(r.random() for r in draws),
            c.opponent_plays,
        )
        history = None
        for mode, setup in (("A", base), ("B", replace(base, config=MODE_B))):
            outcomes = {}
            for plan in arms[mode]:
                decisions = Decisions(c.seat, plan, behavior)
                result = resolve(setup, decisions)
                prior = result.declarations[: c.position - 1]
                if history is not None and prior != history:
                    raise ValueError("Unmatched public history")
                history = prior
                outcomes[plan.name] = observe(result, decisions)
            count = str(sum(x.action is Declaration.PLAY for x in history))
            record(buckets[mode].setdefault(count, empty()), outcomes)
    return buckets
