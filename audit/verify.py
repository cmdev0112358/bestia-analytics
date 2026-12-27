"""Read the completed campaign and reconcile exports against sufficient statistics."""

import csv
import json
import math
import zlib
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import combinations
from pathlib import Path

from bestia.cards import create_deck
from bestia.estimates import assess, choose
from bestia.hand_classes import class_count
from bestia.sampling import digest, encode
from bestia.study_output import ACTIONS, METRICS, PAIRS, checksum
from bestia.study_runner import summaries
from run_campaign import Design, Job, recover, settings

OUT = Path(__file__).resolve().parent
ROOT = OUT.parent / "results/v6/final_campaign_02"
CACHE = OUT / "verified"
DESIGN = Design(250, 2500, 2026122321, 2026122322, 2026122312)
PROFILES = ("usual", "high", "mixed", "mixed_high")
JOBS = [Job(n, p, f) for n in range(5, 11) for p in range(1, n + 1) for f in PROFILES]
PASS = ("fold", "few", "redeal")
TOTAL = 365560


def check(ok: bool, label: object) -> None:
    if not ok:
        raise ValueError(label)


def inventory(path: Path, expected: set[str]) -> Counter:
    actual = set()
    sizes = Counter()
    for f in path.iterdir():
        check(not f.is_symlink() and f.resolve() == f.absolute(), f)
        actual.add(f.name)
        if f.is_file():
            sizes[f.name if f.suffix != ".z" else "checkpoints"] += f.stat().st_size
    check(actual == expected, (path, actual ^ expected))
    return sizes


def check_events(
    e: dict, job: Job, mode: str, action: str, n: int, prior: int
) -> tuple:
    table = job.table
    own = job.position % table
    pool = 39 - 3 * table
    price = 3 if mode == "A" else 4
    entering = action not in PASS
    t = [e.get(f"t{i}", 0) for i in range(4)]
    active = sum(t)
    no = e.get("no_declarer", 0)
    lone = e.get("lone_declarer_withdraws", 0)
    canceled = no + lone
    seats = declared = exchanges = spent = accepted = first = leaders = offers = 0
    active_total = pool_total = decl_total = discards = changed = remaining = (
        players
    ) = 0
    for key, v in e.items():
        check(type(v) is int and 0 < v <= n, key)
        kind, _, suffix = key.partition(":")
        if kind == "active_count":
            k = int(suffix)
            check(0 <= k <= table and k != 1, key)
            active_total += v
            players += v * k
        elif kind == "pool":
            k = int(suffix)
            check(0 <= k <= pool and (mode == "B" or (pool - k) % 3 == 0), key)
            pool_total += v
            remaining += k * v
        elif kind == "declarers":
            k = int(suffix)
            check(prior + entering <= k <= prior + entering + table - job.position, key)
            decl_total += v
            declared += k * v
        elif kind == "discard":
            check(mode == "B" and entering, key)
            discards += v
            if suffix != "keep":
                cards = suffix.split("+")
                check(
                    action == "H3"
                    and len(set(cards)) == len(cards) <= 2
                    and all(
                        c.split("-")[0] in {"Due", "Quattro", "Cinque", "Sei", "Sette"}
                        for c in cards
                    ),
                    key,
                )
                changed += v
        elif kind in {"seat", "leader", "first", "exchange", "redeal", "limited"}:
            s, _, x = suffix.partition(":")
            check(0 <= int(s) < table, key)
            if kind == "seat":
                seats += v
            elif kind == "first":
                first += v
                check(
                    (int(s) or table) < job.position
                    if prior
                    else (
                        int(s) == own if entering else (int(s) or table) > job.position
                    ),
                    key,
                )
            elif kind == "leader":
                leaders += v
                check(v <= e.get(f"first:{s}", 0) and v <= e.get(f"seat:{s}", 0), key)
            elif kind == "exchange":
                check(mode == "B" and x in ("0", "1", "2"), key)
                exchanges += v
                spent += int(x) * v
            elif kind == "limited":
                check(mode == "B", key)
            else:
                check(x in ("accepted", "folded", "unavailable"), key)
                offers += v
                if x == "accepted":
                    accepted += v
                    check(v <= e.get(f"seat:{s}", 0), key)
        else:
            check(
                key
                in {
                    "t0",
                    "t1",
                    "t2",
                    "t3",
                    "changed",
                    "accepted",
                    "folded",
                    "unavailable",
                    "no_declarer",
                    "lone_declarer_withdraws",
                },
                key,
            )
    check(
        decl_total == pool_total == active_total == n
        and active == e.get(f"seat:{own}", 0),
        "histograms",
    )
    check(
        no == e.get("declarers:0", 0)
        and lone <= e.get("declarers:1", 0)
        and canceled == e.get("active_count:0", 0)
        and leaders == n - canceled
        and first == n - no,
        "cancellation",
    )
    check(
        seats == players == declared + accepted - lone
        and offers + declared == (n - no) * table,
        "seats",
    )
    check(
        exchanges == (declared if mode == "B" else 0)
        and remaining + spent + price * accepted == pool * n,
        "cards",
    )
    check(
        discards == (n if mode == "B" and entering else 0)
        and changed == e.get("changed", 0)
        and discards - changed == e.get(f"exchange:{own}:0", 0),
        "discards",
    )
    for x in ("accepted", "folded", "unavailable"):
        check(e.get(x, 0) == e.get(f"redeal:{own}:{x}", 0), x)
    check(active == (n - lone if entering else e.get("accepted", 0)), action)
    if action == "fold" or (action == "few" and prior >= 3):
        check(active == 0, action)
    if action == "few":
        check(active <= e.get("declarers:1", 0) + e.get("declarers:2", 0), action)
    if action == "redeal":
        check(not e.get("folded"), action)
    return t[1] + 2 * t[2] + 3 * t[3] - 3 * t[0], 9 * t[0] + t[1] + 4 * t[2] + 9 * t[3]


def check_pair(n: int, left: tuple, right: tuple, pair: list) -> None:
    a, b = left
    c, d = right
    s, q = pair
    check(
        type(s) is type(q) is int
        and s == a - c
        and s * s <= n * q <= 36 * n * n
        and (b + d - q) % 2 == 0
        and q >= abs(s),
        "pair moments",
    )
    check(
        (n * (b + d - q) - 2 * a * c) ** 2 <= 4 * (n * b - a * a) * (n * d - c * c),
        "covariance",
    )


def inspect_data(data: dict, job: Job, stage: str, count: int, stats: Counter) -> None:
    check(set(data) == {"A", "B"} and data["A"].keys() == data["B"].keys(), "modes")
    stats[stage + "_draws"] += sum(g["n"] for g in data["A"].values())
    for mode, groups in data.items():
        names = (*PASS, "keep") if mode == "A" else (*PASS, "keep", "H3")
        check(sum(g["n"] for g in groups.values()) == count, "allocation")
        for h, g in groups.items():
            n = g["n"]
            check(
                h in map(str, range(job.position))
                and type(n) is int
                and n > 0
                and n == data["A"][h]["n"]
                and tuple(g["actions"]) == names,
                "context",
            )
            stats[stage + "_histories"] += 1
            moments = {}
            for name, e in g["actions"].items():
                moments[name] = check_events(e, job, mode, name, n, int(h))
                stats[stage + "_rounds"] += n
                stats[stage + "_canceled"] += e.get("no_declarer", 0) + e.get(
                    "lone_declarer_withdraws", 0
                )
                stats[stage + "_active"] += sum(e.get(f"t{i}", 0) for i in range(4))
                stats[stage + "_unavailable"] += e.get("unavailable", 0)
            check(len(g["pairs"]) == math.comb(len(names), 2), "pairs")
            for a, b in combinations(names, 2):
                check_pair(n, moments[a], moments[b], g["pairs"][a + "|" + b])
                stats[stage + "_paired_observations"] += n


def close(a: float, b: float) -> None:
    check(math.isfinite(a) and abs(a - b) < 1e-9, (a, b))


def ratio_check(
    rows: list, value: float | None, error: float | None, scale: int
) -> None:
    # Each row holds weight per draw, allocation, eligible count, total and squared total.
    k = sum(r[2] for r in rows)
    check(
        (value is None) == (k == 0) and (error is None) == (k < 2), "missing statistic"
    )
    if k:
        mass = sum(w * m for w, _, m, _, _ in rows)
        mu = sum(w * s for w, _, _, s, _ in rows) / mass
        close(value, mu / scale)
        if k >= 2:
            if len(rows) == 1:
                _, _, _, s, q = rows[0]
                variance = (k * q - s * s) / (k * k * (k - 1))
            else:
                variance = sum(
                    w
                    * w
                    * (n * (m * q - s * s) + (n - m) * (s - m * mu) ** 2)
                    / (m * (n - 1))
                    for w, n, m, s, q in rows
                    if m
                ) / (mass * mass)
            check(variance >= -1e-13 and error >= 0, "variance")
            close(error, math.sqrt(max(0, variance)) / scale)


def numerical(s: dict, strata: list) -> None:
    for name, v in s["actions"].items():
        rows = {key: [] for key in METRICS}
        for w, n, g in strata:
            m = g["n"]
            events = g["actions"].get(name, {})
            t = [events.get(f"t{i}", 0) for i in range(4)]
            k = sum(t)
            r = t[0]
            a = t[1] + 2 * t[2] + 3 * t[3]
            b = t[1] + 4 * t[2] + 9 * t[3]
            stats = [
                (m, k, k),
                (m, r, r),
                (m, a, b),
                (m, a - 3 * r, b + 9 * r),
                (k, a - 3 * r, b + 9 * r),
                (k, r, r),
                (k, a, b),
                *((k, x, x) for x in t),
            ]
            for key, entry in zip(METRICS, stats, strict=True):
                rows[key].append((w / n, n, *entry))
        for key in METRICS:
            value = v[key]
            ratio_check(
                rows[key], value, v[key + "_se"], 3 if key.endswith("ev") else 1
            )
            lo, hi = (
                (-1, 1)
                if key.endswith("ev")
                else (0, 3 if key.endswith("tricks") else 1)
            )
            check(value is None or lo - 1e-12 <= value <= hi + 1e-12, key)
        if v["active"]:
            close(sum(v[f"p{i}"] for i in range(4)), 1)
            close(v["active_risk"], v["p0"])
            close(v["tricks"], v["q"] * v["active_tricks"])
        close(v["risk"], v["q"] * (v["active_risk"] or 0))
        check(
            0 <= v["changed_rate"] <= 1 + 1e-12
            and 0 < v["active_effective"] + 1 <= v["active"] + 1.00001
            and v["active"] <= s["n"] - v["canceled"],
            "active",
        )
    for key, (diff, se) in s["pairs"].items():
        rows = [(w / n, n, g["n"], *g["pairs"].get(key, (0, 0))) for w, n, g in strata]
        ratio_check(rows, diff, se, 3)


def compare(reader: object, expected: list) -> None:
    actual = next(reader, None)
    target = ["" if v is None else str(v) for v in expected]
    if actual != target:
        raise ValueError(
            (
                "export",
                target[:12],
                actual and [(x, y) for x, y in zip(actual, target) if x != y][:3],
            )
        )


def verify_rows(
    folder: Path,
    job: Job,
    contexts: list,
    signature: str,
    marker: dict,
    counts: Counter,
) -> list:
    from bestia.study_runner import reduce_blocks

    frozen = {}
    cache = []
    with (
        (folder / "actions.csv").open(newline="", encoding="utf8") as af,
        (folder / "pairs.csv").open(newline="", encoding="utf8") as pf,
    ):
        actions, pairs = csv.reader(af), csv.reader(pf)
        compare(actions, ACTIONS)
        compare(pairs, PAIRS)
        for stage, n in (("train", 250), ("validation", 2500)):
            training = stage == "train"
            data = {}
            for i in range(105):
                path = folder / f"{stage}-{i:03}.z"
                block = recover(path, signature, n)
                try:
                    inspect_data(block, job, stage, n, counts)
                except Exception as exc:
                    raise ValueError(path) from exc
                data[i] = [block]
            lookup = {
                (mode, c.key.label): (c.count, n, reduce_blocks(data[i], mode))
                for mode in "AB"
                for i, c in enumerate(contexts)
            }
            seen = set()
            for key, s in summaries(contexts, data):
                pos, profile, mode, hand, h = key
                check(
                    key not in seen
                    and 0 < s["effective"] <= s["n"] + 1e-6
                    and 0 < s["frequency"] <= 1 + 1e-12,
                    key,
                )
                seen.add(key)
                population = hand == "population"
                strata = (
                    [lookup[mode, c.key.label] for c in contexts]
                    if population
                    else [lookup[mode, hand]]
                )
                numerical(
                    s,
                    [
                        (w, num, g.get(h, {"actions": {}, "pairs": {}, "n": 0}))
                        for w, num, g in strata
                    ],
                )
                if training:
                    choice = choose(s)
                    frozen[encode(key)] = choice
                else:
                    fallback = encode(key) not in frozen
                    choice = {
                        **assess(
                            s, frozen[encode((*key[:-1], "all") if fallback else key)]
                        ),
                        "fallback": fallback,
                    }
                common = [
                    "exploration" if training else stage,
                    job.table,
                    0,
                    pos,
                    pos % job.table,
                    profile,
                    mode,
                    hand,
                    "",
                    "",
                    h,
                    s["n"],
                    s["draws"],
                    s["frequency"],
                    s["effective"],
                    s["population"],
                    s["n"],
                    0,
                    encode(choice),
                ]
                compact = {}
                for name, v in s["actions"].items():
                    e = v["events"]
                    compare(
                        actions,
                        [
                            *common,
                            name,
                            v["active"],
                            v["active_effective"],
                            v["nonparticipating"],
                            v["canceled"],
                            encode(e),
                            v["changed_rate"],
                            *(v[k + suffix] for k in METRICS for suffix in ("", "_se")),
                            s["n"] - v["canceled"],
                            e.get("accepted", 0),
                            0,
                            e.get("unavailable", 0),
                            e.get("fallback", 0),
                        ],
                    )
                    counts["action_rows"] += 1
                    if not population:
                        compact[name] = {
                            k: v[k]
                            for k in (
                                "ev",
                                "ev_se",
                                "risk",
                                "risk_se",
                                "tricks",
                                "tricks_se",
                                "q",
                                "active_risk",
                                "active",
                                "changed_rate",
                            )
                        }
                        if name == "H3":
                            compact[name]["exchange"] = [
                                e.get(f"exchange:{pos % job.table}:{i}", 0)
                                for i in range(3)
                            ]
                for pair, (diff, se) in s["pairs"].items():
                    compare(
                        pairs,
                        [
                            *common,
                            *pair.split("|"),
                            diff,
                            se,
                            pair in s["equal_pairs"],
                            s["effective"] < 100,
                        ],
                    )
                    counts["pair_rows"] += 1
                counts[
                    stage + ("_population" if population else "_class") + "_summaries"
                ] += 1
                if not population:
                    cache.append(
                        [
                            stage,
                            mode,
                            hand,
                            h,
                            s["population"],
                            s["n"],
                            choice,
                            compact,
                            s["pairs"],
                        ]
                    )
            if training:
                check(
                    json.loads((folder / "selection.json").read_bytes())
                    == {"manifest": signature, "extra": {}, "choices": frozen},
                    "selection",
                )
        check(
            next(actions, None) is None and next(pairs, None) is None,
            "trailing records",
        )
        for field in ("action_rows", "pair_rows"):
            check(marker[field] == counts[field], field)
    return cache


def batch_check(args: tuple) -> tuple:
    job, signature, stamp = args
    folder = ROOT / job.name
    files = {"actions.csv", "pairs.csv", "metadata.json", "selection.json"}
    sizes = inventory(
        folder,
        files
        | {"complete.json"}
        | {
            f"{stage}-{i:03}.z" for stage in ("train", "validation") for i in range(105)
        },
    )
    contexts, meta = settings(job, DESIGN)
    check(signature == digest(meta) == checksum(folder / "metadata.json"), "manifest")
    marker = json.loads((folder / "complete.json").read_bytes())
    check(
        checksum(folder / "complete.json") == stamp
        and marker["schema_version"] == "1.0"
        and marker["sha256"] == {f: checksum(folder / f) for f in files},
        "marker",
    )
    counts = Counter(batches=1, checkpoints=210)
    try:
        cache = verify_rows(folder, job, contexts, signature, marker, counts)
    except Exception as exc:
        raise ValueError(job.name) from exc
    payload = zlib.compress(encode(cache).encode(), 1)
    (CACHE / (job.name + ".bin")).write_bytes(payload)
    return counts, sizes, digest(cache)


def main() -> None:
    sizes = inventory(
        ROOT, {"campaign.json", "index.json", ".lock"} | {j.name for j in JOBS}
    )
    plan = json.loads((ROOT / "campaign.json").read_bytes())
    index = json.loads((ROOT / "index.json").read_bytes())
    check(
        plan["format"] == 1
        and plan["launcher"] == checksum(OUT.parent / "run_campaign.py")
        and plan["design"] == {**vars(DESIGN), "classes": ["all"]}
        and set(plan["batches"]) == set(index["batches"]) == {j.name for j in JOBS}
        and digest(plan) == index["campaign"] == checksum(ROOT / "campaign.json"),
        "plan",
    )
    contexts, meta = settings(JOBS[-1], DESIGN)
    population = {
        c.key.label: sum(class_count(c.key, i) for i in create_deck()) for c in contexts
    }
    check(
        len(population) == 105
        and population == meta["population"]
        and sum(population.values()) == TOTAL,
        "population",
    )
    CACHE.mkdir(exist_ok=True)
    jobs = [(j, plan["batches"][j.name], index["batches"][j.name]) for j in JOBS]
    counts = Counter()
    hashes = {}
    with ProcessPoolExecutor(max_workers=4) as pool:
        for j, (c, b, signature) in zip(JOBS, pool.map(batch_check, jobs), strict=True):
            counts.update(c)
            sizes.update(b)
            hashes[j.name] = signature
            if len(hashes) % 10 == 0:
                print(len(hashes), j.name, flush=True)
    report = {
        "campaign": digest(plan),
        "index": checksum(ROOT / "index.json"),
        "design": plan["design"],
        "counts": counts,
        "bytes": sizes,
        "weights": population,
        "styles": meta["styles"],
        "sources": list(meta["sources"]),
        "cache_hashes": hashes,
    }
    (OUT / "integrity.json").write_text(json.dumps(report, indent=2), encoding="utf8")
    print(counts, sizes)


if __name__ == "__main__":
    main()
