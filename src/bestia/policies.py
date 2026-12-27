"""Study assumptions. All choices operate on the engine's immutable decision views."""

from dataclasses import dataclass
from itertools import combinations
from random import Random

from bestia.cards import Card, Rank
from bestia.rounds import (
    Declaration,
    DeclarationView,
    ExchangeView,
    PlayView,
    RedealAction,
    RedealView,
    RoundResult,
    play_mode_a_round,
    play_mode_b_round,
)
from bestia.rules import MODE_A, RoundSetup
from bestia.strategies import (
    baseline_card_play,
    baseline_exchange,
    baseline_redeal_discard,
)
from bestia.table_model import probability, request

PASSING = ("fold", "few", "redeal")
TYPES = ("cautious", "baseline", "aggressive")
PLAYS = ("H4", "side", "save", "draw", "history", "secured")
SCENES = ("baseline", "usual", "high", "mixed", "mixed_high")


def lineup(table: int, weights: tuple[int, ...], seed: int) -> tuple[str, ...]:
    return tuple(Random(seed).choices(TYPES, weights=weights, k=table))


def tilt(p: float, style: str, shift: float) -> float:
    """Move a fraction of the distance to the chosen endpoint, preserving certainties."""
    if style == "baseline" or p in (0, 1):
        return p
    if style == "cautious":
        return p * (1 - shift)
    return p + shift * (1 - p)


def play_card(view: PlayView, policy: str) -> Card:
    if policy not in PLAYS:
        raise ValueError(f"Unknown trick policy: {policy}")
    legal = view.legal_cards
    if len(legal) == 1 or view.current_trick or policy == "H4":
        return baseline_card_play(view)
    trump = view.trump_indicator.suit
    sides = [c for c in legal if c.suit != trump]
    trumps = [c for c in legal if c.suit == trump]

    def strength(c: Card) -> tuple[bool, int, str]:
        return c.suit == trump, c.rank, c.suit.value

    if policy == "side":
        aces = [c for c in sides if c.rank == Rank.ASSO]
        if aces:
            return max(aces, key=strength)
    if policy == "save" and trumps:
        return max(sides, key=strength) if sides else min(trumps, key=strength)
    if policy == "draw" and trumps:
        return min(trumps, key=strength)
    if policy == "history":
        # Avoid suits in which another player has already shown a void.
        voids = {
            t.plays[0].card.suit
            for t in view.completed_tricks
            if any(
                p.seat != view.seat and p.card.suit != t.plays[0].card.suit
                for p in t.plays
            )
        }
        fresh = [c for c in legal if c.suit not in voids]
        if fresh:
            return max(fresh, key=strength)
    if policy == "secured" and any(
        t.winner == view.seat for t in view.completed_tricks
    ):
        return min(legal, key=strength)
    return baseline_card_play(view)


def label(cards: tuple[Card, ...]) -> str:
    return "+".join(f"{c.rank.name.title()}-{c.suit.value.title()}" for c in cards)


@dataclass(frozen=True)
class Plan:
    name: str
    discard: tuple[Card, ...] = ()
    play: str = "H4"

    @property
    def enters(self) -> bool:
        return self.name not in PASSING


def plans(mode: str, fixed: tuple[Card, ...], plays: tuple[str, ...]) -> list[Plan]:
    result = [Plan(n) for n in (*PASSING, "keep")]
    if mode == "B":
        result.append(Plan("H3"))
        for size in (1, 2):
            for cards in combinations(fixed[:3], size):
                result.append(Plan("drop " + label(cards), cards))
    result.extend(Plan("keep/" + p, play=p) for p in plays if p != "H4")
    return result


@dataclass(frozen=True)
class Behavior:
    scene: str
    styles: tuple[str, ...]
    call_shift: float
    redeal_shift: float
    calls: tuple[float, ...]
    draws: tuple[float, ...]
    opponent_plays: tuple[str, ...] = ()

    def accepts(self, view: DeclarationView | RedealView) -> bool:
        anchor = {"mixed": "usual", "mixed_high": "high"}.get(self.scene, self.scene)
        style = self.styles[view.seat] if self.scene.startswith("mixed") else "baseline"
        if isinstance(view, DeclarationView):
            return self.calls[view.seat] < tilt(
                probability(view, anchor), style, self.call_shift
            )
        return self.draws[view.seat] < tilt(
            request(view, anchor), style, self.redeal_shift
        )


@dataclass
class Decisions:
    seat: int
    plan: Plan
    behavior: Behavior
    discarded: tuple[Card, ...] = ()
    fallback: bool = False

    def declare(self, view: DeclarationView) -> Declaration:
        yes = (
            self.plan.enters if view.seat == self.seat else self.behavior.accepts(view)
        )
        return Declaration.PLAY if yes else Declaration.PASS

    def redeal(self, view: RedealView) -> RedealAction:
        if view.seat == self.seat:
            count = sum(d.action is Declaration.PLAY for d in view.declarations)
            yes = self.plan.name == "redeal" or (self.plan.name == "few" and count <= 2)
        else:
            yes = self.behavior.accepts(view)
        return RedealAction.REQUEST if yes else RedealAction.FOLD

    def exchange(self, view: ExchangeView) -> tuple[Card, ...]:
        if view.seat != self.seat:
            return baseline_exchange(view)
        chosen = (
            baseline_exchange(view) if self.plan.name == "H3" else self.plan.discard
        )
        self.fallback = not any(set(x) == set(chosen) for x in view.legal_discard_sets)
        self.discarded = () if self.fallback else chosen
        return self.discarded

    def play(self, view: PlayView) -> Card:
        if view.seat == self.seat:
            return play_card(view, self.plan.play)
        policies = self.behavior.opponent_plays
        return play_card(view, policies[view.seat] if policies else "H4")


def resolve(setup: RoundSetup, decisions: Decisions) -> RoundResult:
    if setup.config == MODE_A:
        return play_mode_a_round(
            setup, decisions.declare, decisions.play, redeal=decisions.redeal
        )
    return play_mode_b_round(
        setup,
        decisions.declare,
        decisions.play,
        redeal=decisions.redeal,
        exchange=decisions.exchange,
        discard=baseline_redeal_discard,
    )
