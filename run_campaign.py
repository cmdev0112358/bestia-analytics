"""Offline Bestia campaign. The default action only prints the plan."""

import argparse
import csv
import json
import math
import os
import re
import shutil
import signal
import sys
import zlib
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import asdict, dataclass, field
from multiprocessing import get_context
from pathlib import Path
from time import monotonic, time_ns

from bestia.estimates import accumulate, assess, choose, empty
from bestia.sampling import BLOCK, Batch, Context, digest, encode, simulate
from bestia.study import configure, parse
from bestia.study_output import ACTIONS, PAIRS, SCHEMA_VERSION, checksum, export
from bestia.study_runner import save, summaries

PROFILES = ("usual", "high", "mixed", "mixed_high")
FINAL = "final_campaign_02"
MAX_WORKERS = 4
MIB = 1024**2
RESERVE = 2048 * MIB
PER_BATCH = 96 * MIB
FILES = ("metadata.json", "selection.json", "actions.csv", "pairs.csv")
ARMS = 9  # A: fold, few, redeal, keep. B also has H3.


@dataclass(frozen=True)
class Design:
    train: int
    validation: int
    seed: int
    validation_seed: int
    table_seed: int
    classes: tuple[str, ...] = ("all",)

    @property
    def size(self) -> int:
        return 105 if self.classes == ("all",) else len(self.classes)


CAMPAIGN = Design(250, 2500, 2026122321, 2026122322, 2026122312)
BENCH = Design(32, 96, 2026122331, 2026122332, 2026122312)


@dataclass(frozen=True)
class Job:
    table: int
    position: int
    profile: str

    @property
    def name(self) -> str:
        return f"n{self.table:02d}_p{self.position:02d}_{self.profile}"


GRID = tuple(
    Job(n, p, profile)
    for n in range(5, 11)
    for p in range(1, n + 1)
    for profile in PROFILES
)
SAMPLE = (
    Job(5, 1, "usual"),
    Job(6, 4, "mixed"),
    Job(7, 7, "high"),
    Job(8, 2, "mixed_high"),
    Job(9, 8, "usual"),
    Job(10, 6, "mixed"),
)


def settings(job: Job, design: Design) -> tuple[list[Context], dict]:
    args = parse(
        [
            "--run",
            job.name,
            "--table",
            str(job.table),
            "--positions",
            str(job.position),
            "--dealer",
            "0",
            "--profiles",
            job.profile,
            "--plays",
            "H4",
            "--opponent-play",
            "H4",
            "--classes",
            *design.classes,
            "--train",
            str(design.train),
            "--extra",
            "0",
            "--validation",
            str(design.validation),
            "--seed",
            str(design.seed),
            "--validation-seed",
            str(design.validation_seed),
            "--table-seed",
            str(design.table_seed),
        ]
    )
    contexts, meta = configure(args)
    if len(contexts) != design.size:
        raise ValueError("Unexpected catalogue size")
    return contexts, meta


def duration(seconds: float) -> str:
    hours, remainder = divmod(int(seconds), 3600)
    return f"{hours:02}:{remainder // 60:02}:{remainder % 60:02}"


def peak_bytes() -> int:
    """Peak working set of this process only, without an external monitor."""
    if sys.platform == "win32":
        import ctypes as ct

        class Memory(ct.Structure):
            _fields_ = [
                ("size", ct.c_uint32),
                ("faults", ct.c_uint32),
                ("peak", ct.c_size_t),
                ("other", ct.c_size_t * 7),
            ]

        info = Memory()
        kernel = ct.WinDLL("kernel32")
        if not kernel.K32GetProcessMemoryInfo(
            ct.c_void_p(-1), ct.byref(info), ct.sizeof(info)
        ):
            raise OSError("Unable to read working set")
        return info.peak
    import resource

    return resource.getrusage(resource.RUSAGE_SELF).ru_maxrss * (
        1 if sys.platform == "darwin" else 1024
    )


def check_space(folder: Path, remaining: int) -> int:
    free = shutil.disk_usage(folder).free
    required = RESERVE + remaining * PER_BATCH
    if free < required:
        raise OSError(f"Need {required / MIB:.0f} MiB free, found {free / MIB:.0f} MiB")
    return free


def safe_path(path: Path) -> None:
    if path.is_symlink() or path.resolve() != path.absolute():
        raise ValueError(f"Linked path refused: {path}")
    if path.is_file() and path.stat().st_nlink != 1:
        raise ValueError(f"Multiple file links refused: {path}")


@contextmanager
def exclusive(path: Path):
    """Advisory lock released by the operating system even after a crash."""
    safe_path(path)
    with path.open("a+b") as stream:
        stream.seek(0)
        if os.name == "nt":
            import msvcrt

            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def ensure(path: Path, data: dict) -> None:
    if path.exists():
        if path.read_text(encoding="utf-8") != encode(data):
            raise ValueError(f"Incompatible or damaged {path}")
    else:
        save(path, encode(data))


def verify(folder: Path, meta: dict) -> dict:
    """Verify a sealed batch against the intended settings and exported data."""
    marker = json.loads((folder / "complete.json").read_bytes())
    if marker["schema_version"] != SCHEMA_VERSION or set(marker["sha256"]) != set(
        FILES
    ):
        raise ValueError(f"Invalid completion record: {folder}")
    for name in FILES:
        if checksum(folder / name) != marker["sha256"][name]:
            raise ValueError(f"Invalid checksum: {folder / name}")
    if (folder / "metadata.json").read_bytes() != encode(meta).encode():
        raise ValueError(f"Unexpected metadata: {folder}")
    selection = json.loads((folder / "selection.json").read_bytes())
    if selection["manifest"] != digest(meta) or selection["extra"]:
        raise ValueError(f"Invalid selection: {folder}")
    for name, fields, key in (
        ("actions.csv", ACTIONS, "action_rows"),
        ("pairs.csv", PAIRS, "pair_rows"),
    ):
        with (folder / name).open(encoding="utf-8", newline="") as stream:
            reader = csv.reader(stream)
            if (
                next(reader) != fields
                or sum(1 for _ in reader) != marker[key]
                or marker[key] <= 0
            ):
                raise ValueError(f"Incorrect header or count: {folder / name}")
    return marker


def calculate(
    context: Context, stage: str, seed: int, count: int, deadline: float
) -> tuple[dict, int, int]:
    """One class and phase. Original 64-trial stream boundaries are preserved."""
    totals = {"A": {}, "B": {}}
    for start in range(0, count, BLOCK):
        if monotonic() >= deadline:
            raise TimeoutError("Benchmark time limit reached")
        block = simulate(
            Batch(context, seed, stage, start // BLOCK, min(BLOCK, count - start))
        )
        for mode, groups in block.items():
            for prior, stats in groups.items():
                accumulate(totals[mode].setdefault(prior, empty()), stats)
    return totals, os.getpid(), peak_bytes()


def checkpoint(path: Path, signature: str, data: dict) -> None:
    payload = encode([data, digest([signature, path.name, data])]).encode()
    temporary = path.with_suffix(".z.tmp")
    with temporary.open("wb") as stream:
        stream.write(zlib.compress(payload, level=3))
        stream.flush()
        os.fsync(stream.fileno())
    temporary.replace(path)


def recover(path: Path, signature: str, count: int) -> dict:
    try:
        decoder = zlib.decompressobj()
        raw = decoder.decompress(path.read_bytes(), 8 * MIB)
        if not decoder.eof or decoder.unused_data:
            raise ValueError("Incomplete or oversized payload")
        data, stored = json.loads(raw)
        name = path.name.removesuffix(".tmp")
        if stored != digest([signature, name, data]) or any(
            sum(g["n"] for g in data[m].values()) != count for m in "AB"
        ):
            raise ValueError("Checksum or count mismatch")
        return data
    except (zlib.error, ValueError, TypeError, KeyError, AttributeError) as error:
        raise ValueError(f"Invalid class checkpoint: {path}") from error


def restore_class(path: Path, signature: str, count: int) -> dict | None:
    """Preserve bad files and salvage a complete write interrupted before rename."""
    for candidate in (path, path.with_suffix(".z.tmp")):
        if not candidate.exists():
            continue
        safe_path(candidate)
        try:
            data = recover(candidate, signature, count)
        except ValueError:
            quarantine = candidate.with_name(f"{candidate.name}.bad-{time_ns()}")
            safe_path(quarantine)
            if quarantine.exists():
                raise FileExistsError(quarantine)
            candidate.rename(quarantine)
            print(f"Damaged checkpoint preserved as {quarantine}", flush=True)
            continue
        if candidate != path:
            candidate.replace(path)
        return data
    return None


class Paused(Exception):
    """No work remains in flight. It is safe to leave this session."""


@dataclass
class Session:
    until: float = float("inf")
    interrupted: bool = False

    def interrupt(self, signum: int, frame: object) -> None:
        self.interrupted = True

    @property
    def stopping(self) -> bool:
        return self.interrupted or monotonic() >= self.until

    def check(self) -> None:
        if self.stopping:
            raise Paused("Ctrl+C" if self.interrupted else "Session time limit")


def worker_start() -> None:
    # Only the coordinator controls shutdown. Finish jobs already submitted.
    signal.signal(signal.SIGINT, signal.SIG_IGN)


@dataclass
class Progress:
    total: int
    started: float
    done: int = 0
    computed: int = 0
    last: float = 0
    peaks: dict = field(default_factory=dict)
    session: Session = field(default_factory=Session)
    phase_seconds: dict = field(default_factory=dict)

    def report(self, label: str, force: bool = False) -> None:
        now = monotonic()
        if not force and now - self.last < 15:
            return
        self.last = now
        elapsed = now - self.started
        eta = (
            duration(elapsed * (self.total - self.done) / self.computed)
            if self.computed
            else "warming up"
        )
        if self.done == self.total:
            eta = "00:00:00"
        print(
            f"{label} | {self.done:,}/{self.total:,} draws ({100 * self.done / self.total:.3f}%)"
            f" | elapsed {duration(elapsed)} | ETA {eta}",
            flush=True,
        )


def run_phase(
    folder: Path,
    pool: ProcessPoolExecutor,
    workers: int,
    contexts: list[Context],
    signature: str,
    stage: str,
    seed: int,
    count: int,
    progress: Progress,
    deadline: float,
) -> dict:
    started = monotonic()
    results = {}
    pending = {}
    index = 0
    label = f"{folder.name} {stage}"
    draining = False
    while index < len(contexts) or pending:
        if monotonic() >= deadline:
            raise TimeoutError("Benchmark time limit reached")
        if progress.session.stopping:
            if not pending:
                progress.session.check()
            if not draining:
                print(
                    f"Stopping after {len(pending)} in-flight jobs are saved.",
                    flush=True,
                )
                draining = True
        while (
            index < len(contexts)
            and len(pending) < workers
            and not progress.session.stopping
        ):
            i = index
            index += 1
            path = folder / f"{stage}-{i:03}.z"
            cached = restore_class(path, signature, count)
            if cached is not None:
                results[i] = [cached]
                progress.done += count
            else:
                future = pool.submit(
                    calculate, contexts[i], stage, seed, count, deadline
                )
                pending[future] = (i, path)
        if pending:
            ready, _ = wait(pending, timeout=1, return_when=FIRST_COMPLETED)
            for future in ready:
                i, path = pending.pop(future)
                data, pid, peak = future.result()
                progress.peaks[pid] = max(peak, progress.peaks.get(pid, 0))
                checkpoint(path, signature, data)
                results[i] = [data]
                progress.done += count
                progress.computed += count
        progress.report(label)
    progress.report(label, True)
    progress.phase_seconds[label] = monotonic() - started
    progress.session.check()
    return results


def batch(
    folder: Path,
    pool: ProcessPoolExecutor,
    workers: int,
    contexts: list[Context],
    meta: dict,
    progress: Progress,
    deadline: float,
) -> dict:
    signature = digest(meta)
    ensure(folder / "metadata.json", meta)
    training = run_phase(
        folder,
        pool,
        workers,
        contexts,
        signature,
        "train",
        meta["seed"],
        meta["train"],
        progress,
        deadline,
    )
    choices = {}
    rows = []
    for key, summary in summaries(contexts, training):
        choice = choose(summary)
        choices[encode(key)] = choice
        rows.append(("exploration", key, summary, choice))
    del training
    ensure(
        folder / "selection.json",
        {"manifest": signature, "extra": {}, "choices": choices},
    )
    validation = run_phase(
        folder,
        pool,
        workers,
        contexts,
        signature,
        "validation",
        meta["validation_seed"],
        meta["validation"],
        progress,
        deadline,
    )
    for key, summary in summaries(contexts, validation):
        exact = encode(key) in choices
        frozen = choices[encode(key if exact else (*key[:-1], "all"))]
        rows.append(
            (
                "validation",
                key,
                summary,
                {**assess(summary, frozen), "fallback": not exact},
            )
        )
    check_space(folder, 1)
    export(folder, meta, rows)
    return verify(folder, meta)


def inspect_batch(folder: Path, meta: dict, size: int) -> dict | None:
    if not folder.exists():
        return None
    safe_path(folder)
    allowed = set(FILES) | {"complete.json"}
    allowed.update(
        f"{phase}-{i:03}.z" for phase in ("train", "validation") for i in range(size)
    )
    for f in folder.iterdir():
        safe_path(f)
        quarantined = re.fullmatch(
            r"(train|validation)-[0-9]{3}\.z(\.tmp)?\.bad-[0-9]+", f.name
        )
        if not f.is_file() or (
            not quarantined and f.name.removesuffix(".tmp") not in allowed
        ):
            raise ValueError(f"Unknown file in batch: {f}")
    manifest = folder / "metadata.json"
    if not manifest.exists():
        if any(f.name != "metadata.json.tmp" for f in folder.iterdir()):
            raise ValueError(f"Missing metadata: {folder}")
        return None
    ensure(manifest, meta)
    if (folder / "complete.json").exists():
        return verify(folder, meta)
    if not (folder / "selection.json").exists() and any(folder.glob("validation-*.z*")):
        raise ValueError(f"Missing frozen selection: {folder}")
    return None


def campaign(
    root: Path,
    jobs: tuple[Job, ...],
    design: Design,
    workers: int,
    start: float,
    deadline: float = float("inf"),
    session: Session | None = None,
) -> dict:
    if not 1 <= workers <= MAX_WORKERS or len(set(jobs)) != len(jobs) or not jobs:
        raise ValueError("Invalid worker count or job list")
    session = session or Session()
    session.check()
    for parent in (root.parent.parent, root.parent, root):
        safe_path(parent)
    root.mkdir(exist_ok=True, parents=True)
    names = [job.name for job in jobs]
    allowed = set(names) | {
        ".lock",
        "campaign.json",
        "campaign.json.tmp",
        "index.json",
        "index.json.tmp",
    }
    for item in root.iterdir():
        safe_path(item)
        if item.name not in allowed or item.is_dir() != (item.name in names):
            raise ValueError(f"Unexpected campaign path: {item}")
    with exclusive(root / ".lock"):
        manifest = root / "campaign.json"
        if not manifest.exists() and any(
            p.name not in (".lock", "campaign.json.tmp") for p in root.iterdir()
        ):
            raise ValueError("Refusing to adopt an unrelated directory")
        settings_list = [settings(job, design) for job in jobs]
        plan = {
            "format": 1,
            "launcher": checksum(Path(__file__)),
            "design": asdict(design),
            "batches": {
                name: digest(meta)
                for name, (_, meta) in zip(names, settings_list, strict=True)
            },
        }
        ensure(manifest, plan)
        per_job = design.size * (design.train + design.validation)
        progress = Progress(len(jobs) * per_job, start, session=session)
        seals = {}
        remaining = []
        for i, (job, (_, meta)) in enumerate(zip(jobs, settings_list, strict=True)):
            session.check()
            folder = root / job.name
            marker = inspect_batch(folder, meta, design.size)
            if marker is not None:
                seals[job.name] = digest(marker)
                progress.done += per_job
                progress.report(f"Verified and skipped {job.name}", True)
            else:
                remaining.append(i)
        index = root / "index.json"
        if index.exists() and remaining:
            raise ValueError("Campaign index exists but a completed batch is missing")
        available = (
            check_space(root, len(remaining))
            if remaining
            else shutil.disk_usage(root).free
        )
        print(
            f"Free {available / MIB:.0f} MiB | {len(remaining)} batches pending",
            flush=True,
        )
        timings = {}
        if remaining:
            with ProcessPoolExecutor(
                max_workers=workers,
                mp_context=get_context("spawn"),
                initializer=worker_start,
            ) as pool:
                for number, i in enumerate(remaining):
                    session.check()
                    if monotonic() >= deadline:
                        raise TimeoutError("Benchmark time limit reached")
                    check_space(root, len(remaining) - number)
                    name = jobs[i].name
                    folder = root / name
                    folder.mkdir(exist_ok=True)
                    contexts, meta = settings_list[i]
                    before = monotonic()
                    marker = batch(
                        folder, pool, workers, contexts, meta, progress, deadline
                    )
                    seals[name] = digest(marker)
                    timings[name] = monotonic() - before
                    progress.report(
                        f"Verified {name} ({len(seals)}/{len(names)})", True
                    )
        ensure(
            index, {"campaign": digest(plan), "batches": {k: seals[k] for k in names}}
        )
        return {
            "elapsed_seconds": monotonic() - start,
            "computed_draws": progress.computed,
            "parent_peak": peak_bytes(),
            "worker_peaks": progress.peaks,
            "batch_seconds": timings,
            "phase_seconds": progress.phase_seconds,
            "free_bytes": available,
        }


def main() -> None:
    start = monotonic()
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--launch", action="store_true", help="Start or resume the final campaign"
    )
    mode.add_argument(
        "--resume", action="store_true", help="Resume an existing final campaign only"
    )
    mode.add_argument(
        "--benchmark", action="store_true", help="Run the smaller offline timing sample"
    )
    parser.add_argument(
        "--workers", type=int, choices=range(1, MAX_WORKERS + 1), default=MAX_WORKERS
    )
    parser.add_argument(
        "--max-hours", type=float, help="Session hours before draining submitted work"
    )
    args = parser.parse_args()
    if args.max_hours is not None and (
        not math.isfinite(args.max_hours * 3600) or args.max_hours <= 0
    ):
        parser.error("--max-hours must be positive and finite")
    if Path.cwd().resolve() != Path(__file__).resolve().parent:
        parser.error("Run from the Bestia project root")
    design, jobs = (BENCH, SAMPLE) if args.benchmark else (CAMPAIGN, GRID)
    draws = len(jobs) * design.size * (design.train + design.validation)
    print(
        f"{len(jobs)} batches | {draws:,} draws | {draws * ARMS:,} rounds | "
        f"{len(jobs) * design.size * 2:,} checkpoints | {args.workers} workers"
    )
    if not (args.launch or args.benchmark or args.resume):
        print("Plan only. Use --launch, --resume or --benchmark.")
        return
    base = Path("results/v6")
    root = base / (f"benchmark_{time_ns()}" if args.benchmark else FINAL)
    for path in (base.parent, base, root):
        safe_path(path)
    if args.resume and not (root / "campaign.json").is_file():
        parser.error(f"No existing campaign at {root}")
    print(root, flush=True)
    base.mkdir(exist_ok=True, parents=True)
    session = Session(start + args.max_hours * 3600 if args.max_hours else float("inf"))
    previous = signal.signal(signal.SIGINT, session.interrupt)
    try:
        with exclusive(base / ".campaign.lock"):
            stats = campaign(
                root,
                jobs,
                design,
                args.workers,
                start,
                start + 230 if args.benchmark else float("inf"),
                session=session,
            )
    except Paused as pause:
        print(
            f"{pause}. Paused safely after {duration(monotonic() - start)}. "
            "Use --launch to start or resume the final campaign."
            if not args.benchmark
            else f"Benchmark paused: {pause}",
            flush=True,
        )
        return
    finally:
        signal.signal(signal.SIGINT, previous)
    if args.benchmark:
        files = [f for name in jobs for f in (root / name.name).iterdir()]
        stats["checkpoints_bytes"] = sum(
            f.stat().st_size for f in files if f.suffix == ".z"
        )
        stats["export_bytes"] = sum(f.stat().st_size for f in files if f.suffix != ".z")
        stats["rounds"] = stats["computed_draws"] * ARMS
        save(root / "benchmark.json", encode(stats))
        print(encode(stats), flush=True)
    else:
        print(
            f"Campaign verified in {duration(stats['elapsed_seconds'])}. See {root / 'index.json'}."
        )


if __name__ == "__main__":
    main()
