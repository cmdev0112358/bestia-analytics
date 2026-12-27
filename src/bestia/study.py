"""Offline matched Bestia study. Supply a fresh run name under results/v6."""

import argparse
import json
import re
import sys
from collections.abc import Callable
from hashlib import sha256
from pathlib import Path
from time import monotonic

from bestia.estimates import MIN_SAMPLE, SCREEN_MULTIPLIER
from bestia.hand_classes import classify_hand
from bestia.policies import PLAYS, SCENES, TYPES, label, lineup
from bestia.sampling import BLOCK, Context, digest, encode, population
from bestia.study_output import SCHEMA_VERSION, export
from bestia.study_runner import save, study
from bestia.table_model import SCENARIOS
from bestia.table_study import card


def parse(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--run", required=True)
    p.add_argument("--resume", action="store_true")
    p.add_argument("--workers", type=int, choices=range(1, 6), default=1)
    p.add_argument(
        "--seconds", type=int, help="Soft limit checked between simulation batches"
    )
    p.add_argument("--table", type=int, choices=range(5, 11), default=7)
    p.add_argument("--dealer", type=int, default=0)
    p.add_argument("--positions", type=int, nargs="+")
    p.add_argument("--profiles", choices=SCENES, nargs="+", default=["usual", "mixed"])
    p.add_argument("--plays", choices=PLAYS, nargs="+", default=list(PLAYS))
    opponents = p.add_mutually_exclusive_group()
    opponents.add_argument(
        "--opponent-play",
        choices=PLAYS,
        default="H4",
        help="One trick policy for all opponents (default H4)",
    )
    opponents.add_argument(
        "--seat-plays",
        choices=PLAYS,
        nargs="+",
        help="One opponent trick policy per absolute seat from zero",
    )
    opponents.add_argument(
        "--type-plays",
        choices=PLAYS,
        nargs=3,
        help="Policies for cautious, baseline and aggressive types",
    )
    source = p.add_mutually_exclusive_group()
    source.add_argument(
        "--cards", nargs=4, help="Three Rank-Suit cards followed by indicator"
    )
    source.add_argument("--classes", nargs="+", help="Class labels or all")
    styles = p.add_mutually_exclusive_group()
    styles.add_argument(
        "--seats", nargs="+", choices=TYPES, help="Mixed types from seat zero"
    )
    styles.add_argument("--weights", type=int, nargs=3, default=[1, 1, 1])
    p.add_argument("--table-seed", type=int, default=60000)
    p.add_argument("--call-shift", type=float, default=0.2)
    p.add_argument("--redeal-shift", type=float, default=0.2)
    p.add_argument("--seed", type=int, default=60001)
    p.add_argument("--validation-seed", type=int, default=60002)
    p.add_argument("--train", type=int, default=4)
    p.add_argument("--extra", type=int, default=2)
    p.add_argument("--validation", type=int, default=8)
    a = p.parse_args(argv)
    a.positions = a.positions or [1, (a.table + 1) // 2, a.table]
    if not re.fullmatch("[a-zA-Z0-9][a-zA-Z0-9_-]*", a.run):
        p.error("Invalid run name")
    if (
        min(a.positions) < 1
        or max(a.positions) > a.table
        or not 0 <= a.dealer < a.table
    ):
        p.error("Invalid seat or position")
    if a.seed == a.validation_seed or min(a.train, a.validation) < 2 or a.extra < 0:
        p.error(
            "Need distinct seeds, at least two trials per phase and nonnegative extra"
        )
    if a.seconds is not None and a.seconds < 1:
        p.error("Expected positive seconds")
    if (
        (a.seats and len(a.seats) != a.table)
        or min(a.weights) < 0
        or not sum(a.weights)
    ):
        p.error("Invalid mixture or seat list")
    if a.seat_plays and len(a.seat_plays) != a.table:
        p.error("Supply exactly one trick policy per seat")
    if not all(0 <= v <= 1 for v in (a.call_shift, a.redeal_shift)):
        p.error("Shifts must be fractions")
    for group in (a.positions, a.profiles, a.plays, a.classes or []):
        if len(set(group)) != len(group):
            p.error("Duplicate context")
    return a


def opponent_lineup(
    a: argparse.Namespace, styles: tuple[str, ...], profile: str
) -> tuple[str, ...]:
    """Non-mixed profiles have baseline type at every seat."""
    if a.seat_plays:
        return tuple(a.seat_plays)
    if a.type_plays:
        mapping = dict(zip(TYPES, a.type_plays, strict=True))
        return tuple(
            mapping[s if profile.startswith("mixed") else "baseline"] for s in styles
        )
    return (a.opponent_play,) * a.table


def configure(a: argparse.Namespace) -> tuple[list[Context], dict]:
    fixed = tuple(map(card, a.cards or ()))
    if fixed:
        keys = {classify_hand(fixed[:3], fixed[3]): 1}
    else:
        pop = population()
        keys = {
            k: pop.count(k)
            for k in pop.classes
            if not a.classes or a.classes == ["all"] or k.label in a.classes
        }
        if a.classes and a.classes != ["all"] and len(keys) != len(a.classes):
            raise ValueError("Unknown class label")
    styles = tuple(a.seats or lineup(a.table, tuple(a.weights), a.table_seed))
    lineups = {p: opponent_lineup(a, styles, p) for p in a.profiles}
    contexts = [
        Context(
            a.table,
            a.dealer,
            pos,
            profile,
            key,
            count,
            fixed,
            styles,
            a.call_shift,
            a.redeal_shift,
            tuple(a.plays),
            lineups[profile],
        )
        for pos in a.positions
        for profile in a.profiles
        for key, count in keys.items()
    ]
    meta = {
        k: v
        for k, v in vars(a).items()
        if k not in ("run", "resume", "seconds", "workers")
    }
    base = Path(__file__).parent
    modules = (
        "cards",
        "rules",
        "rounds",
        "class_experiments",
        "hand_classes",
        "strategies",
        "table_model",
        "table_study",
        "study",
        "study_runner",
        "study_output",
        "sampling",
        "policies",
        "estimates",
    )
    meta.update(
        version="1.0-rc",
        schema_version=SCHEMA_VERSION,
        opponent_lineups=lineups,
        python=sys.version,
        block=BLOCK,
        styles=styles,
        sources={
            m: sha256((base / (m + ".py")).read_bytes()).hexdigest() for m in modules
        },
        exact=label(fixed[:3]),
        indicator=label(fixed[3:]),
        population={k.label: v for k, v in keys.items()},
        assumptions=SCENARIOS,
        baseline="H2/H6, 0.5 redeal",
        modes=["A", "B"],
        protocol={
            "mandatory_overtaking": True,
            "recycle": False,
            "redeal_draws": [3, 4],
            "max_exchange": [0, 2],
            "minimum_effective": MIN_SAMPLE,
            "paired_se_multiplier": SCREEN_MULTIPLIER,
            "tie_order": "fold, few, redeal, keep, H3, fixed in combination order",
            "unseen_history": "frozen all-history choice",
        },
        policies="H3/H7, configured opponent leads, H4 responses, keep on fixed shortage, few requests at 1-2 declarers",
        sampling="Matched within context. Exploratory top-up once on sparse or close entry. Fixed independent validation.",
        normalization="Incremental pot share. SIMULATED with assumed behavior. See docs/release/MATHEMATICS.md.",
    )
    return contexts, meta


def resume_metadata(manifest: Path, meta: dict) -> dict:
    """Accept only identical experiments, including the verified pre-migration build."""
    original = manifest.read_text(encoding="utf-8")
    if original == encode(meta):
        return meta
    old = json.loads(original)
    if (
        old.get("version") == "6.0"
        and meta["opponent_play"] == "H4"
        and not meta["type_plays"]
        and not meta["seat_plays"]
        and digest(old.get("sources"))
        == "19fb8d237743fa6aa61c5683ac7abd8ef0f2e4bf23948b734f33b720e34981a2"
    ):
        legacy = meta.copy()
        for field in (
            "schema_version",
            "opponent_lineups",
            "opponent_play",
            "seat_plays",
            "type_plays",
        ):
            del legacy[field]
        legacy.update(
            version="6.0",
            sources=old["sources"],
            policies="H3/H4/H7, keep on fixed shortage, few requests at 1-2 declarers",
            normalization="Incremental pot share. SIMULATED with assumed behavior. See docs/v6/REPORT.md.",
        )
        common = old["sources"].keys() & meta["sources"].keys()
        if encode(legacy) == original and all(
            old["sources"][k] == meta["sources"][k] for k in common
        ):
            return legacy
    raise ValueError("Incompatible resume")


def execute(
    a: argparse.Namespace, *, report: Callable[[Path, dict, list], None] | None = None
) -> Path:
    start = monotonic()
    contexts, meta = configure(a)
    root = Path("results") / "v6" / a.run
    for part in (root.parent.parent, root.parent, root):
        if part.resolve() != part.absolute() or part.is_symlink():
            raise ValueError("Linked run path")
    manifest = root / "metadata.json"
    if a.resume:
        if any(
            f.resolve() != f.absolute() or f.is_symlink() or not f.is_file()
            for f in root.iterdir()
        ):
            raise ValueError("Unexpected checkpoint path")
        meta = resume_metadata(manifest, meta)
    else:
        root.mkdir(parents=True, exist_ok=False)
        save(manifest, encode(meta))
    deadline = start + a.seconds if a.seconds else float("inf")
    rows = study(root, contexts, meta, a.workers, deadline)
    export(root, meta, rows)
    if report is not None:
        report(root, meta, rows)
    print(f"{root} in {monotonic() - start:.2f} seconds")
    return root


if __name__ == "__main__":
    execute(parse())
