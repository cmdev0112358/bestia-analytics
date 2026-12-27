"""Run and resume matched studies, freezing choices before validation."""

import json
from collections.abc import Iterator
from concurrent.futures import ProcessPoolExecutor
from itertools import groupby
from multiprocessing import get_context
from pathlib import Path
from time import monotonic

from bestia.estimates import (
    accumulate,
    assess,
    choose,
    empty,
    merge,
    summarize,
    uncertain,
)
from bestia.sampling import BLOCK, Batch, Context, digest, encode, simulate


def save(path: Path, content: str) -> None:
    temp = path.with_suffix(path.suffix + ".tmp")
    with temp.open("w", encoding="utf-8", newline="") as stream:
        stream.write(content)
    temp.replace(path)


def reduce_blocks(blocks: list[dict], mode: str) -> dict:
    subsets = {
        h: merge([b[mode][h] for b in blocks if h in b[mode]])
        for h in sorted({h for b in blocks for h in b[mode]})
    }
    return {"all": merge(list(subsets.values())), **subsets}


def summaries(
    contexts: list[Context], blocks: dict[int, list[dict]]
) -> Iterator[tuple[tuple, dict]]:
    """Report each stratum and the physical mixture for a complete catalogue."""
    for (pos, profile), entries in groupby(
        enumerate(contexts), lambda x: (x[1].position, x[1].profile)
    ):
        entries = list(entries)
        for mode in "AB":
            strata = []
            for i, c in entries:
                groups = reduce_blocks(blocks[i], mode)
                strata.append((c.count, groups["all"]["n"], groups))
                for h, g in groups.items():
                    yield (
                        (pos, profile, mode, c.key.label, h),
                        summarize([(c.count, groups["all"]["n"], g)]),
                    )
            if len(strata) == 105:
                for h in ["all", *map(str, range(pos))]:
                    rows = [(w, n, groups.get(h, empty())) for w, n, groups in strata]
                    if any(g["n"] for _, _, g in rows):
                        yield (pos, profile, mode, "population", h), summarize(rows)


def run_stage(
    root: Path,
    pool: ProcessPoolExecutor | None,
    contexts: list[Context],
    stage: str,
    seed: int,
    allocations: dict[int, int],
    signature: str,
    deadline: float,
    workers: int,
    *,
    combine: bool = False,
) -> dict[int, list[dict]]:
    """Keep the original per-block API. Full studies combine blocks as they finish."""
    jobs = [
        (i, Batch(contexts[i], seed, stage, j, min(BLOCK, n - j * BLOCK)))
        for i, n in allocations.items()
        for j in range((n + BLOCK - 1) // BLOCK)
    ]
    # Reduce in block order even with a mixture of cached and new results.
    # Only the current wave and one aggregate per context need to be resident.
    results = {i: [{"A": {}, "B": {}}] if combine else [] for i in allocations}
    for start in range(0, len(jobs), workers):
        if monotonic() >= deadline:
            raise TimeoutError("Stopped at batch boundary. Resume with --resume.")
        wave = []
        for i, batch in jobs[start : start + workers]:
            path = root / f"{stage}-{i}-{batch.index}.json"
            cached = path.exists()
            future = pool.submit(simulate, batch) if pool and not cached else None
            wave.append((i, batch, path, cached, future))

        for i, batch, path, cached, future in wave:
            if cached:
                data, checksum = json.loads(path.read_text(encoding="utf-8"))
                if digest([signature, path.name, batch.size, data]) != checksum:
                    raise ValueError(f"Bad checkpoint {path.name}")
            else:
                data = future.result() if future else simulate(batch)
                checksum = digest([signature, path.name, batch.size, data])
                save(path, encode([data, checksum]))
            for mode in "AB":
                groups = data[mode]
                if sum(g["n"] for g in groups.values()) != batch.size:
                    raise ValueError(f"Invalid deal count in {path.name}")
                if combine:
                    aggregate = results[i][0][mode]
                    for prior, group in groups.items():
                        accumulate(aggregate.setdefault(prior, empty()), group)
            if not combine:
                results[i].append(data)
        done = min(start + workers, len(jobs))
        if done == len(jobs) or start % (workers * 10) == 0:
            print(f"{stage} {done}/{len(jobs)} blocks", flush=True)
    return results


def study(
    root: Path, contexts: list[Context], meta: dict, workers: int, deadline: float
) -> list:
    signature = digest(meta)
    pool = (
        ProcessPoolExecutor(workers, mp_context=get_context("spawn"))
        if workers > 1
        else None
    )

    def stage(name: str, seed: int, allocations: dict) -> dict:
        return run_stage(
            root,
            pool,
            contexts,
            name,
            seed,
            allocations,
            signature,
            deadline,
            workers,
            combine=True,
        )

    try:
        train = stage(
            "train", meta["seed"], dict.fromkeys(range(len(contexts)), meta["train"])
        )
        extra = {}
        if meta["extra"]:
            for i, c in enumerate(contexts):
                for _, s in summaries([c], {0: train[i]}):
                    if uncertain(s, choose(s)):
                        extra[i] = meta["extra"]
                        break
            for i, blocks in stage("extra", meta["seed"], extra).items():
                train[i].extend(blocks)
        rows = []
        choices = {}
        for key, s in summaries(contexts, train):
            choices[encode(key)] = choose(s)
            rows.append(("exploration", key, s, choices[encode(key)]))
        frozen = encode({"manifest": signature, "extra": extra, "choices": choices})
        path = root / "selection.json"
        if path.exists():
            if path.read_text(encoding="utf-8") != frozen:
                raise ValueError("Frozen selection mismatch")
        elif any(root.glob("validation-*.json")):
            raise ValueError("Missing frozen selection")
        else:
            save(path, frozen)
        del train
        validation = stage(
            "validation",
            meta["validation_seed"],
            dict.fromkeys(range(len(contexts)), meta["validation"]),
        )
        for key, s in summaries(contexts, validation):
            exact = encode(key) in choices
            choice = choices[encode(key if exact else (*key[:-1], "all"))]
            rows.append(
                ("validation", key, s, {**assess(s, choice), "fallback": not exact})
            )
        return rows
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
