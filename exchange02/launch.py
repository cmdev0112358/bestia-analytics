"""Preview, benchmark, launch or resume the isolated exchange campaign."""

import argparse
import json
import math
import signal
import zlib
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from multiprocessing import get_context
from pathlib import Path
from time import monotonic, time_ns

import run_campaign as rc
from bestia.estimates import choose, summarize
from bestia.sampling import Context, digest
from bestia.study_output import checksum
from refinement.launch import guarded_folder
from refinement.selection import BASE, PROJECT, contexts_for, require

from .design import (
    TARGET,
    WORKERS,
    benchmark,
    cohort,
    load_plan,
    ranked,
    specification,
    total,
)
from .worker import calculate, validate


def read_block(path: Path, signature: str, context: Context, count: int) -> dict:
    rc.safe_path(path)
    decoder = zlib.decompressobj()
    raw = decoder.decompress(path.read_bytes(), 8 * rc.MIB)
    require(decoder.eof and not decoder.unused_data, "Invalid compressed checkpoint")
    groups, stored = json.loads(raw)
    require(
        stored == digest([signature, path.name.removesuffix(".tmp"), groups]),
        "Invalid checkpoint digest",
    )
    validate(context, groups, count)
    return groups


def restore(path: Path, signature: str, context: Context, count: int) -> bool:
    for candidate in (path, path.with_suffix(".z.tmp")):
        if not candidate.exists():
            continue
        rc.safe_path(candidate)
        try:
            read_block(candidate, signature, context, count)
        except (zlib.error, ValueError, TypeError, KeyError, AttributeError):
            bad = candidate.with_name(f"{candidate.name}.bad-{time_ns()}")
            require(not bad.exists(), bad)
            candidate.rename(bad)
            print(f"Preserved damaged file as {bad}", flush=True)
            continue
        if candidate != path:
            candidate.replace(path)
        return True
    return False


def train(item: dict, c: Context, groups: dict) -> dict:
    """Only choose between exchange plans. Keep the incumbent on absent data or a tie."""
    choices = {}
    for h, current in item["histories"].items():
        g = groups.get(h)
        best = None
        if g:
            best = choose(summarize([(c.count, item["train"], g)]))
        candidate = best["declare"] if g and g["pairs"]["keep|H3"][0] else current
        choices[h] = {
            "current": current,
            "candidate": candidate,
            "unrestricted": best,
            "n": g["n"] if g else 0,
        }
    return choices


def freeze(root: Path, spec: dict, contexts: list) -> dict:
    signature = digest(spec)
    choices = []
    hashes = []
    for i, (item, c) in enumerate(zip(spec["items"], contexts, strict=True)):
        path = root / f"train-{i:03}.z"
        groups = read_block(path, signature, c, item["train"])
        choices.append(train(item, c, groups))
        hashes.append(checksum(path))
    family = sum(v["current"] != v["candidate"] for d in choices for v in d.values())
    return {
        "campaign": signature,
        "training": hashes,
        "choices": choices,
        "family": family,
    }


def marker(root: Path, spec: dict, frozen: dict, contexts: list) -> dict:
    signature = digest(frozen)
    hashes = []
    for i, (item, c) in enumerate(zip(spec["items"], contexts, strict=True)):
        path = root / f"validation-{i:03}.z"
        read_block(path, signature, c, item["validation"])
        hashes.append(checksum(path))
    return {
        "campaign": digest(spec),
        "frozen": signature,
        "validation": hashes,
        "draws": total(spec),
    }


def phase(
    root: Path,
    pool: ProcessPoolExecutor,
    spec: dict,
    contexts: list,
    signature: str,
    stage: str,
    seed: int,
    progress: rc.Progress,
) -> None:
    start = monotonic()
    pending = {}
    index = 0
    draining = False
    rc.check_space(root, 4)
    while pending or index < len(contexts):
        if progress.session.stopping:
            if not pending:
                progress.session.check()
            if not draining:
                print(
                    f"Finishing {len(pending)} submitted jobs before pausing.",
                    flush=True,
                )
                draining = True
        while (
            index < len(contexts)
            and len(pending) < WORKERS
            and not progress.session.stopping
        ):
            i = index
            index += 1
            if i % 32 == 0:
                rc.check_space(root, 4)
            count = spec["items"][i][stage]
            path = root / f"{stage}-{i:03}.z"
            c = contexts[i]
            if restore(path, signature, c, count):
                progress.done += count
                continue
            pending[pool.submit(calculate, c, stage, seed, count)] = (path, c, count)
        if pending:
            ready, _ = wait(pending, timeout=1, return_when=FIRST_COMPLETED)
            for future in ready:
                path, c, count = pending.pop(future)
                groups, pid, peak = future.result()
                validate(c, groups, count)
                rc.checkpoint(path, signature, groups)
                progress.peaks[pid] = max(peak, progress.peaks.get(pid, 0))
                progress.done += count
                progress.computed += count
        progress.report(stage)
    progress.report(stage, True)
    progress.phase_seconds[stage] = monotonic() - start
    progress.session.check()


def execute(root: Path, spec: dict, contexts: list, session: rc.Session) -> dict:
    start = monotonic()
    require(
        len(contexts) == len(spec["items"]) and spec["workers"] == WORKERS,
        "Invalid design",
    )
    guarded_folder(root, len(contexts))
    rc.ensure(root / "campaign.json", spec)
    frozen = root / "frozen.json"
    if not frozen.exists():
        require(
            not any(root.glob("validation-*.z*"))
            and not (root / "complete.json").exists(),
            "Missing training freeze after validation",
        )
    progress = rc.Progress(total(spec), start, session=session)
    with ProcessPoolExecutor(
        max_workers=WORKERS,
        mp_context=get_context("spawn"),
        initializer=rc.worker_start,
    ) as pool:
        phase(
            root,
            pool,
            spec,
            contexts,
            digest(spec),
            "train",
            spec["seeds"][0],
            progress,
        )
        trained = freeze(root, spec, contexts)
        rc.ensure(frozen, trained)
        require(checksum(frozen) == digest(trained), "Frozen file changed")
        print(
            f"Frozen {trained['family']} switch proposals before validation.",
            flush=True,
        )
        session.check()
        phase(
            root,
            pool,
            spec,
            contexts,
            digest(trained),
            "validation",
            spec["seeds"][1],
            progress,
        )
    rc.ensure(root / "complete.json", marker(root, spec, trained, contexts))
    return {
        "seconds": monotonic() - start,
        "computed": progress.computed,
        "draws": progress.done,
        "phase_seconds": progress.phase_seconds,
        "worker_peaks": progress.peaks,
        "bytes": sum(p.stat().st_size for p in root.iterdir()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    modes = parser.add_mutually_exclusive_group()
    for flag in ("launch", "resume", "benchmark"):
        modes.add_argument("--" + flag, action="store_true")
    parser.add_argument("--max-hours", type=float)
    args = parser.parse_args()
    require(Path.cwd().resolve() == PROJECT, "Run from the project root")
    if args.max_hours is not None and (
        args.max_hours <= 0 or not math.isfinite(args.max_hours * 3600)
    ):
        parser.error("Expected positive finite hours")
    start = monotonic()
    if args.benchmark:
        spec = specification(benchmark(ranked(cohort())), True)
        root = BASE / f"exchange02_benchmark_{time_ns()}"
    else:
        spec = load_plan()
        root = TARGET
    print(
        f"{root} | {len(spec['items'])} contexts | {total(spec):,} draws | {WORKERS} workers",
        flush=True,
    )
    if not (args.benchmark or args.launch or args.resume):
        contexts_for(spec["items"])
        print("Preview only. Use --launch or --resume.")
        return
    session = rc.Session(
        start + 3600 * args.max_hours if args.max_hours else float("inf")
    )
    previous = signal.signal(signal.SIGINT, session.interrupt)
    try:
        for path in (BASE.parent, BASE, root):
            rc.safe_path(path)
        with rc.exclusive(BASE / ".campaign.lock"):
            if args.resume:
                require(
                    (root / "campaign.json").is_file(), "No matching campaign to resume"
                )
            else:
                require(
                    not root.exists(),
                    "Destination exists. Use --resume for a started run.",
                )
            print(f"Free space: {rc.check_space(BASE, 4) / rc.MIB:.0f} MiB", flush=True)
            contexts = contexts_for(spec["items"])
            session.check()
            stats = execute(root, spec, contexts, session)
            stats["wall_seconds"] = monotonic() - start
            if args.benchmark:
                rc.ensure(root / "benchmark.json", stats)
            print(stats)
    except rc.Paused as exc:
        print(f"{exc}. Paused safely.")
    finally:
        signal.signal(signal.SIGINT, previous)


if __name__ == "__main__":
    main()
