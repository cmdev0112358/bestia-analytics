"""Compare paired policies by public declaration count, seat and opponent profile."""

import argparse
import csv
import json
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass, replace
from itertools import combinations
from math import sqrt
from multiprocessing import get_context
from pathlib import Path
from random import Random
from statistics import mean, stdev

from bestia.cards import Card, Rank, Suit
from bestia.class_experiments import ClassPopulation, derive_seed
from bestia.hand_classes import HandClass, classify_hand
from bestia.rounds import (
    Declaration,
    DeclarationView,
    ExchangeView,
    RedealAction,
    RedealOutcome,
    RedealView,
    RoundResult,
    play_mode_a_round,
    play_mode_b_round,
)
from bestia.rules import MODE_A, MODE_B, RoundSetup, deal_conditioned_round
from bestia.strategies import (
    baseline_card_play,
    baseline_exchange,
    baseline_redeal_discard,
)
from bestia.table_model import SCENARIOS, probability, request

PROFILES = ("baseline", "usual", "high")
POP = None


def init() -> None:
    global POP
    POP = ClassPopulation()


@dataclass(frozen=True)
class Job:
    table: int
    position: int
    key: HandClass
    trials: int
    seed: int
    fixed: tuple[Card, ...] = ()


def play(
    setup: RoundSetup,
    seat: int,
    profile: str,
    action: str,
    calls: tuple[float, ...],
    draws: tuple[float, ...],
) -> RoundResult:
    def declare(view: DeclarationView) -> Declaration:
        yes = (
            action in ("keep", "exchange")
            if view.seat == seat
            else calls[view.seat] < probability(view, profile)
        )
        return Declaration.PLAY if yes else Declaration.PASS

    def redeal(view: RedealView) -> RedealAction:
        yes = (
            action == "redeal"
            if view.seat == seat
            else draws[view.seat] < request(view, profile)
        )
        return RedealAction.REQUEST if yes else RedealAction.FOLD

    def exchange(view: ExchangeView) -> tuple[Card, ...]:
        return () if view.seat == seat and action == "keep" else baseline_exchange(view)

    if setup.config == MODE_A:
        return play_mode_a_round(setup, declare, baseline_card_play, redeal=redeal)
    return play_mode_b_round(
        setup,
        declare,
        baseline_card_play,
        redeal=redeal,
        exchange=exchange,
        discard=baseline_redeal_discard,
    )


def estimate(values: list[float]) -> tuple[float, float | None]:
    return mean(values), stdev(values) / sqrt(len(values)) if len(values) > 1 else None


def summarize(group: list[dict]) -> dict:
    actions = {}
    pay = {}
    size = len(group)
    for name in group[0]:
        rows = [r[name] for r in group]
        pay[name] = [r[0] for r in rows]
        ev, se = estimate(pay[name])
        counts = [sum(r[1] == i for r in rows) for i in range(4)]
        active = sum(counts)
        actions[name] = {
            "ev": ev,
            "se": se,
            "counts": counts,
            "active": active,
            "risk": counts[0] / active if active else None,
            "tricks": sum(i * v for i, v in enumerate(counts)) / active
            if active
            else None,
            "canceled": sum(r[2] for r in rows),
            "unavailable": sum(r[3] for r in rows),
            "changed": sum(r[4] for r in rows),
        }
    pairs = {}
    for left, right in combinations(pay, 2):
        pairs[left + "-" + right] = estimate(
            [x - y for x, y in zip(pay[left], pay[right], strict=True)]
        )
    return {"size": size, "actions": actions, "pairs": pairs}


def simulate(job: Job) -> list[dict]:
    seat = job.position % job.table
    rng = Random(derive_seed(job.seed, job.table, seat, 0, job.key))
    cards, deals, behavior = [Random(rng.getrandbits(128)) for _ in range(3)]
    groups = defaultdict(list)
    for _ in range(job.trials):
        if job.fixed:
            hand, indicator = job.fixed[:3], job.fixed[3]
        else:
            hand, indicator = POP.sample(job.key, cards)
        base = deal_conditioned_round(
            job.table,
            MODE_A,
            deals,
            evaluated_seat=seat,
            known_hand=hand,
            trump_indicator=indicator,
        )
        calls = tuple(behavior.random() for _ in range(job.table))
        draws = tuple(behavior.random() for _ in range(job.table))
        for mode, setup in (("A", base), ("B", replace(base, config=MODE_B))):
            for profile in PROFILES:
                outcomes = {}
                prior = None
                for action in (
                    ("fold", "redeal", "keep")
                    if mode == "A"
                    else ("fold", "redeal", "keep", "exchange")
                ):
                    result = play(setup, seat, profile, action, calls, draws)
                    observed = sum(
                        r.action is Declaration.PLAY
                        for r in result.declarations[: job.position - 1]
                    )
                    if prior is not None and prior != observed:
                        raise ValueError("Pre-decision history changed across actions")
                    prior = observed
                    outcomes[action] = (
                        float(result.settlement.normalized_payoffs[seat]),
                        result.settlement.tricks[seat]
                        if seat in result.active_seats
                        else None,
                        result.settlement.cancellation is not None,
                        any(
                            r.seat == seat and r.outcome is RedealOutcome.UNAVAILABLE
                            for r in result.redeals
                        ),
                        any(r.seat == seat and r.count > 0 for r in result.exchanges),
                    )
                for bucket in ("all", str(prior)):
                    groups[mode, profile, bucket].append(outcomes)
    return [
        {
            "table": job.table,
            "position": job.position,
            "hand": job.key.label,
            "mode": mode,
            "profile": profile,
            "prior": bucket,
            **summarize(group),
        }
        for (mode, profile, bucket), group in sorted(groups.items())
    ]


def card(value: str) -> Card:
    rank, suit = value.lower().split("-")
    return Card(Suit(suit), Rank[rank.upper()])


def run(args: argparse.Namespace) -> None:
    from bestia.table_view import render

    fixed = tuple(card(s) for s in args.cards or ())
    positions = sorted(set(args.positions or [1, (args.table + 1) // 2, args.table]))
    if min(positions) < 1 or max(positions) > args.table or args.trials < 2:
        raise ValueError("Invalid position or trial count")
    keys = [classify_hand(fixed[:3], fixed[3])] if fixed else ClassPopulation().classes
    jobs = [
        Job(args.table, p, k, args.trials, args.seed, fixed)
        for p in positions
        for k in keys
    ]
    root = args.output
    root.mkdir(exist_ok=False, parents=True)
    metadata = {
        "version": "5.0",
        "table": args.table,
        "positions": positions,
        "dealer": 0,
        "trials": args.trials,
        "seed": args.seed,
        "cards": args.cards,
        "assumptions": SCENARIOS,
        "rounds": len(jobs) * args.trials * 21,
        "profiles": PROFILES,
    }
    print(
        f"{metadata['rounds']:,} simulated rounds across {len(jobs)} groups", flush=True
    )
    rows = []
    with ProcessPoolExecutor(
        max_workers=args.workers,
        mp_context=get_context("spawn"),
        initializer=None if fixed else init,
    ) as pool:
        for i, chunk in enumerate(pool.map(simulate, jobs), 1):
            rows.extend(chunk)
            if i % 5 == 0 or i == len(jobs) or fixed:
                print(f"{i}/{len(jobs)} groups", flush=True)
    (root / "metadata.json").write_text(
        json.dumps(metadata, indent=2), encoding="utf-8"
    )
    (root / "results.json").write_text(
        json.dumps(rows, allow_nan=False), encoding="utf-8"
    )
    with (root / "actions.csv").open("w", encoding="utf-8", newline="") as file:
        writer = None
        for r in rows:
            for name, metrics in r["actions"].items():
                row = {k: v for k, v in r.items() if k not in ("actions", "pairs")}
                row.update(action=name, **metrics)
                if writer is None:
                    writer = csv.DictWriter(file, fieldnames=list(row))
                    writer.writeheader()
                writer.writerow(row)
    (root / "report.html").write_text(render(metadata, rows), encoding="utf-8")
    print((root / "report.html").resolve())


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--table", type=int, choices=range(5, 11), default=7)
    p.add_argument("--positions", type=int, nargs="+")
    p.add_argument(
        "--cards", nargs=4, help="Three cards and indicator in Rank-Suit format"
    )
    p.add_argument("--trials", type=int, default=800)
    p.add_argument("--seed", type=int, default=50001)
    p.add_argument("--workers", type=int, choices=range(1, 7), default=5)
    p.add_argument("--output", type=Path, required=True)
    run(p.parse_args())


if __name__ == "__main__":
    main()
