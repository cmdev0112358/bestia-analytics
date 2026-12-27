"""Run, resume or benchmark the sealed local refinement. Default is preview only."""

import argparse
import json
import math
import re
import signal
from concurrent.futures import ProcessPoolExecutor
from multiprocessing import get_context
from pathlib import Path
from time import monotonic, time_ns

import run_campaign as rc
from bestia.estimates import choose
from bestia.sampling import digest, encode
from bestia.study_output import checksum
from bestia.study_runner import summaries

from .selection import (
    BASE,
    BENCH_SEEDS,
    DESIGN,
    ORIGINAL,
    PROJECT,
    SEEDS,
    SIZE,
    TARGET,
    TRAIN,
    VALIDATION,
    allocation,
    contexts_for,
    histories,
    key_for,
    load_plan,
    original_rows,
    require,
)

BENCH_SIZE = 48
BENCH_COUNTS = (128, 1152)


def sample(items: list) -> list:
    ordered = sorted(items, key=allocation)
    return [
        ordered[(2 * i + 1) * len(items) // (2 * BENCH_SIZE)] for i in range(BENCH_SIZE)
    ]


def specification(plan: dict, benchmark: bool) -> dict:
    items = sample(plan["contexts"]) if benchmark else plan["contexts"]
    return {
        "schema": 1,
        "selection": digest(plan),
        "launcher": checksum(Path(__file__)),
        "acceptance_policy": checksum(Path(__file__).with_name("evidence.py")),
        "benchmark": benchmark,
        "design": DESIGN,
        "allocations": [list(allocation(t)) for t in items],
        "samples": list(BENCH_COUNTS if benchmark else (TRAIN, VALIDATION)),
        "seeds": list(BENCH_SEEDS if benchmark else SEEDS),
    }


def guarded_folder(root: Path, size: int) -> None:
    rc.safe_path(root)
    root.mkdir(exist_ok=True)
    names = {"campaign.json", "frozen.json", "complete.json", "benchmark.json"}
    names.update(
        f"{stage}-{i:03}.z" for stage in ("train", "validation") for i in range(size)
    )
    for f in root.iterdir():
        rc.safe_path(f)
        quarantine = re.fullmatch(
            r"(train|validation)-\d{3}\.z(\.tmp)?\.bad-\d+", f.name
        )
        require(f.is_file() and (f.name.removesuffix(".tmp") in names or quarantine), f)
        if not (root / "campaign.json").exists():
            require(f.name == "campaign.json.tmp", f"Unidentified directory {root}")


def original_choices(contexts: list) -> dict:
    rows = original_rows(contexts)
    index = json.loads((ORIGINAL / "index.json").read_bytes())
    selections = {}
    for c in contexts:
        name = rc.Job(c.table, c.position, c.profile).name
        if name not in selections:
            marker = ORIGINAL / name / "complete.json"
            path = ORIGINAL / name / "selection.json"
            for f in (marker, path):
                rc.safe_path(f)
            require(
                checksum(marker) == index["batches"][name]
                and checksum(path)
                == json.loads(marker.read_bytes())["sha256"]["selection.json"],
                name,
            )
            selections[name] = json.loads(path.read_bytes())["choices"]
        for mode, h in histories(c):
            row = rows[key_for(c, mode, h)]
            prior = "all" if row["fallback"] == "True" else h
            key = encode((c.position, c.profile, mode, c.key.label, prior))
            require(selections[name][key]["winner"] == row["action"], key)
    return rows


def freeze(contexts: list, training: dict, old: dict) -> dict:
    choices = {}
    for i, c in enumerate(contexts):
        lookup = {(k[2], k[4]): s for k, s in summaries([c], {0: training[i]})}
        for mode, h in histories(c):
            exact = lookup.get((mode, h))
            key = key_for(c, mode, h)
            choices[encode(key)] = {
                "original": old[key]["action"],
                "original_level": old[key]["level"],
                "trained": choose(exact or lookup[mode, "all"]),
                "train_n": exact["n"] if exact else 0,
                "fallback": exact is None,
            }
    return choices


def verify_stage(
    folder: Path, stage: str, count: int, size: int, signature: str
) -> list:
    hashes = []
    for i in range(size):
        path = folder / f"{stage}-{i:03}.z"
        rc.safe_path(path)
        data = rc.recover(path, signature, count)
        require(
            {h: g["n"] for h, g in data["A"].items()}
            == {h: g["n"] for h, g in data["B"].items()},
            path,
        )
        hashes.append(checksum(path))
    return hashes


def execute(
    root: Path,
    spec: dict,
    contexts: list,
    old: dict,
    session: rc.Session,
    start: float,
    deadline: float = float("inf"),
) -> dict:
    size = len(contexts)
    guarded_folder(root, size)
    rc.ensure(root / "campaign.json", spec)
    signature = digest(spec)
    train, validation = spec["samples"]
    total = size * (train + validation)
    progress = rc.Progress(total, start, session=session)
    before = monotonic()
    frozen = root / "frozen.json"
    if not frozen.exists():
        require(
            not any(root.glob("validation-*.z*"))
            and not (root / "complete.json").exists(),
            "Cannot change the frozen training record after validation",
        )
    with ProcessPoolExecutor(
        max_workers=4, mp_context=get_context("spawn"), initializer=rc.worker_start
    ) as pool:
        for i, (stage, count) in enumerate(
            (("train", train), ("validation", validation))
        ):
            session.check()
            rc.check_space(root, 4)
            blocks = rc.run_phase(
                root,
                pool,
                4,
                contexts,
                signature,
                stage,
                spec["seeds"][i],
                count,
                progress,
                deadline,
            )
            hashes = verify_stage(root, stage, count, size, signature)
            if stage == "train":
                data = {
                    "campaign": signature,
                    "training": hashes,
                    "choices": freeze(contexts, blocks, old),
                }
                rc.ensure(frozen, data)
                signature = digest(data)
                require(checksum(frozen) == signature, "Frozen choices damaged")
                print(
                    f"Frozen {len(data['choices'])} decisions before validation.",
                    flush=True,
                )
            del blocks
    marker = {
        "campaign": digest(spec),
        "frozen": signature,
        "validation": hashes,
        "draws": total,
        "rounds": 9 * total,
    }
    rc.ensure(root / "complete.json", marker)
    elapsed = monotonic() - start
    print(f"Verified {total:,} draws in {rc.duration(elapsed)}", flush=True)
    return {
        "wall_seconds": elapsed,
        "execution_seconds": monotonic() - before,
        "computed": progress.computed,
        "worker_peaks": progress.peaks,
        "parent_peak": rc.peak_bytes(),
        "phase_seconds": progress.phase_seconds,
        "draws": total,
        "rounds": total * 9,
        "bytes": sum(p.stat().st_size for p in root.iterdir()),
    }


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = p.add_mutually_exclusive_group()
    for flag in ("launch", "resume", "benchmark"):
        modes.add_argument("--" + flag, action="store_true")
    p.add_argument("--max-hours", type=float)
    args = p.parse_args()
    if args.max_hours is not None and (
        args.max_hours <= 0 or not math.isfinite(args.max_hours * 3600)
    ):
        p.error("Expected positive finite hours")
    require(Path.cwd().resolve() == PROJECT, "Run from the Bestia project root")
    start = monotonic()
    plan = load_plan()
    spec = specification(plan, args.benchmark)
    draws = len(spec["allocations"]) * sum(spec["samples"])
    print(
        f"{len(spec['allocations'])} contexts | {draws:,} draws | {draws * 9:,} rounds | 4 workers"
    )
    if not (args.benchmark or args.launch or args.resume):
        print("Preview only. Choose --launch, --resume or --benchmark.")
        return
    root = BASE / f"refinement_benchmark_{time_ns()}" if args.benchmark else TARGET
    for path in (BASE.parent, BASE, root):
        rc.safe_path(path)
    if args.resume and not (root / "campaign.json").is_file():
        p.error("No existing refinement to resume")
    limit = start + args.max_hours * 3600 if args.max_hours else float("inf")
    deadline = start + 190 if args.benchmark else float("inf")
    session = rc.Session(limit)
    previous = signal.signal(signal.SIGINT, session.interrupt)
    try:
        with rc.exclusive(BASE / ".campaign.lock"):
            print(
                f"{root} | free {rc.check_space(BASE, 4) / rc.MIB:.0f} MiB", flush=True
            )
            items = sample(plan["contexts"]) if args.benchmark else plan["contexts"]
            contexts = contexts_for(items)
            old = original_choices(contexts)
            stats = execute(root, spec, contexts, old, session, start, deadline)
            if args.benchmark:
                stats["estimate_seconds"] = stats["execution_seconds"] * (
                    SIZE * (TRAIN + VALIDATION) / draws
                )
                rc.ensure(root / "benchmark.json", stats)
                print(stats)
    except rc.Paused as exc:
        print(f"{exc}. Paused safely after {rc.duration(monotonic() - start)}.")
    finally:
        signal.signal(signal.SIGINT, previous)


if __name__ == "__main__":
    main()
