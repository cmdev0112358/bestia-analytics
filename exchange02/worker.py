"""Mode B marginal of bestia.sampling.simulate with paired exchange counters."""

import os
from collections import Counter
from itertools import combinations

import run_campaign as rc
from audit.analyze import canonical
from audit.verify import check_events, check_pair
from bestia.estimates import empty, record
from bestia.policies import Behavior, Decisions, plans, resolve
from bestia.rounds import Declaration
from bestia.rules import MODE_B, deal_conditioned_round
from bestia.sampling import BLOCK, Batch, Context, observe, population
from refinement.selection import require

NAMES = ("fold", "few", "redeal", "keep", "H3")


def sample(batch: Batch, groups: dict) -> None:
    c = batch.context
    cards, deals = batch.stream("cards"), batch.stream("deals")
    calls = [batch.stream("call", seat) for seat in range(c.table)]
    draws = [batch.stream("redeal", seat) for seat in range(c.table)]
    arms = {p.name: p for p in plans("B", c.fixed, c.plays)}
    require(
        tuple(arms) == NAMES and not c.fixed and c.plays == ("H4",),
        "Unexpected plan set",
    )
    for _ in range(batch.size):
        hand, indicator = population().sample(c.key, cards)
        setup = deal_conditioned_round(
            c.table,
            MODE_B,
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
        prior = ""
        capacity = None
        outcomes = {}
        # No plan consumes randomness after the deal and public shocks are drawn.
        # Resolve one representative for rule-identical passes on this history.
        for name in ("fold", "redeal", "few", "H3", "keep"):
            if name in ("few", "redeal"):
                alias = canonical(name, c.key.label, prior, c.table - c.position)
                if alias != name:
                    outcomes[name] = outcomes[alias]
                    continue
            if name == "keep" and not outcomes["H3"][1]["changed"]:
                outcomes[name] = outcomes["H3"]
                continue
            decisions = Decisions(c.seat, arms[name], behavior)
            result = resolve(setup, decisions)
            prefix = result.declarations[: c.position - 1]
            if history is None:
                history = prefix
                prior = str(sum(x.action is Declaration.PLAY for x in prefix))
            require(prefix == history, "Unmatched prior")
            outcomes[name] = observe(result, decisions)
            if name == "H3":
                capacity = next(
                    x.draw_pool_before for x in result.exchanges if x.seat == c.seat
                )
        require(capacity is not None and bool(prior), "Missing exchange opportunity")
        if prior not in groups:
            groups[prior] = {**empty(), "joint": Counter()}
        g = groups[prior]
        record(g, {name: outcomes[name] for name in NAMES})
        keep, h3 = (outcomes[k][1]["t0"] for k in ("keep", "H3"))
        g["joint"][f"risk_{keep}{h3}"] += 1
        g["joint"][f"capacity_{min(2, capacity)}"] += 1
        if outcomes["keep"][0] != outcomes["H3"][0]:
            g["joint"]["different"] += 1


def calculate(context: Context, stage: str, seed: int, count: int) -> tuple:
    groups = {}
    for start in range(0, count, BLOCK):
        sample(
            Batch(context, seed, stage, start // BLOCK, min(BLOCK, count - start)),
            groups,
        )
    return groups, os.getpid(), rc.peak_bytes()


def validate(c: Context, groups: dict, draws: int) -> None:
    require(sum(g["n"] for g in groups.values()) == draws, "Unexpected draw count")
    job = rc.Job(c.table, c.position, c.profile)
    for h, g in groups.items():
        n = g["n"]
        require(
            type(n) is int
            and n > 0
            and 0 <= int(h) < c.position
            and tuple(g["actions"]) == NAMES
            and len(g["pairs"]) == 10,
            "Invalid history",
        )
        moments = {
            k: check_events(e, job, "B", k, n, int(h)) for k, e in g["actions"].items()
        }
        for left, right in combinations(NAMES, 2):
            check_pair(n, moments[left], moments[right], g["pairs"][left + "|" + right])
        joint = Counter(g["joint"])
        a = g["actions"]
        require(
            all(type(v) is int and 0 < v <= n for v in joint.values())
            and sum(joint["risk_" + k] for k in ("00", "01", "10", "11")) == n
            and joint["risk_10"] + joint["risk_11"] == a["keep"].get("t0", 0)
            and joint["risk_01"] + joint["risk_11"] == a["H3"].get("t0", 0)
            and sum(joint[f"capacity_{k}"] for k in range(3)) == n
            and joint["capacity_0"] + joint["capacity_1"]
            == a["H3"].get(f"limited:{c.seat}", 0)
            and joint["different"] <= a["H3"].get("changed", 0)
            and joint["different"]
            <= g["pairs"]["keep|H3"][1]
            <= 36 * joint["different"],
            "Invalid joint statistics",
        )
