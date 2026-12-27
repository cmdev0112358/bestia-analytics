"""Stratified initial-hand experiments using paired IID trials per class."""

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass
from fractions import Fraction
from hashlib import sha256
from random import Random

from bestia.cards import Card, create_deck
from bestia.experiments import (
    Arm,
    ArmResult,
    Comparison,
    paired_comparisons,
    policy_trials,
    summarize_arm,
)
from bestia.hand_classes import (
    JOINT_OUTCOME_COUNT,
    Hand,
    HandCatalogue,
    HandClass,
)


@dataclass(frozen=True, slots=True)
class _Pool:
    """A virtual flat array of all physical pairs in one class."""

    groups: tuple[tuple[Card, tuple[Hand, ...]], ...]
    ends: tuple[int, ...]

    @property
    def count(self) -> int:
        return self.ends[-1]

    def at(self, index: int) -> tuple[Hand, Card]:
        if not 0 <= index < self.count:
            raise IndexError("Physical pair index is outside the class.")
        position = bisect_right(self.ends, index)
        previous = self.ends[position - 1] if position else 0
        indicator, hands = self.groups[position]
        return hands[index - previous], indicator


class ClassPopulation:
    """Cache class groups once, then draw uniformly by integer index.

    No card identities are merged, even across symmetric suits. A new
    physical hand and indicator are drawn with replacement in every trial.
    """

    def __init__(self) -> None:
        groups: dict[HandClass, list[tuple[Card, tuple[Hand, ...]]]] = defaultdict(list)
        for indicator in create_deck():
            for key, hands in HandCatalogue(indicator).classes.items():
                groups[key].append((indicator, hands))
        self._pools: dict[HandClass, _Pool] = {}
        for key, entries in groups.items():
            total = 0
            ends = []
            for _, hands in entries:
                total += len(hands)
                ends.append(total)
            self._pools[key] = _Pool(tuple(entries), tuple(ends))
        if sum(pool.count for pool in self._pools.values()) != JOINT_OUTCOME_COUNT:
            raise AssertionError("Incomplete physical population.")

    @property
    def classes(self) -> tuple[HandClass, ...]:
        return tuple(sorted(self._pools, key=lambda key: key.label))

    def count(self, key: HandClass) -> int:
        pool = self._pools.get(key)
        return pool.count if pool else 0

    def weight(self, key: HandClass) -> Fraction:
        return Fraction(self.count(key), JOINT_OUTCOME_COUNT)

    def sample(self, key: HandClass, rng: Random) -> tuple[Hand, Card]:
        pool = self._pools.get(key)
        if pool is None:
            raise ValueError("Class is impossible.")
        return pool.at(rng.randrange(pool.count))


@dataclass(frozen=True, slots=True)
class ClassExperiment:
    seated_count: int
    evaluated_seat: int
    hand_class: HandClass
    trials: int
    seed: int
    dealer: int = 0

    def __post_init__(self) -> None:
        if not 5 <= self.seated_count <= 10:
            raise ValueError("Table must contain five to ten seats.")
        if not all(
            0 <= seat < self.seated_count for seat in (self.evaluated_seat, self.dealer)
        ):
            raise ValueError("Invalid seat.")
        if self.trials < 1:
            raise ValueError("At least one trial is required.")


def derive_seed(master_seed: int, table: int, seat: int, dealer: int,
                key: HandClass) -> int:
    """Stable independent context seeds, independent of sweep iteration order."""
    payload = f"v4.2:{master_seed}:{table}:{seat}:{dealer}:{key.label}"
    return int.from_bytes(sha256(payload.encode()).digest()[:16], "big")


def initial_states(
    experiment: ClassExperiment, population: ClassPopulation,
) -> Iterator[tuple[Hand, Card]]:
    """Restart a dedicated class-sampling stream for each comparison arm."""
    rng = Random(experiment.seed ^ 0xA0761D6478BD642F)
    for _ in range(experiment.trials):
        yield population.sample(experiment.hand_class, rng)


def compare_class(
    experiment: ClassExperiment,
    population: ClassPopulation,
    arms: tuple[Arm, ...],
) -> tuple[tuple[ArmResult, ...], tuple[Comparison, ...]]:
    """Evaluate the same fixed observable policies on a common class sample."""
    if not population.count(experiment.hand_class):
        raise ValueError("Class is impossible.")
    if not arms or len({arm.label for arm in arms}) != len(arms):
        raise ValueError("Provide nonempty arms with unique labels.")
    if any(arm.action.name == "declare_fixed" for arm in arms):
        raise ValueError("Concrete discard sets are specific to one initial hand.")
    results = tuple(
        summarize_arm(
            policy_trials(experiment, arm, initial_states(experiment, population)),
            arm, experiment.evaluated_seat,
        )
        for arm in arms
    )
    return results, paired_comparisons(results)
