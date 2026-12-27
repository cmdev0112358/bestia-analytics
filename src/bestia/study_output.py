"""Versioned, presentation-independent files for local study consumers."""

import csv
from hashlib import file_digest
from pathlib import Path

from bestia.estimates import MIN_SAMPLE
from bestia.sampling import encode
from bestia.study_runner import save

SCHEMA_VERSION = "1.0"
COMMON = [
    "phase",
    "table",
    "dealer",
    "position",
    "seat",
    "profile",
    "mode",
    "hand",
    "exact",
    "indicator",
    "prior",
    "n",
    "draws",
    "frequency",
    "effective",
    "population",
    "resolved",
    "unresolved",
    "selection",
]
METRICS = [
    "q",
    "risk",
    "tricks",
    "ev",
    "active_ev",
    "active_risk",
    "active_tricks",
    "p0",
    "p1",
    "p2",
    "p3",
]
ACTIONS = (
    COMMON
    + [
        "action",
        "active",
        "active_effective",
        "nonparticipating",
        "canceled",
        "events",
        "changed_rate",
    ]
    + [field for key in METRICS for field in (key, key + "_se")]
    + ["played", "requested", "capacity_denied", "unavailable", "fallback"]
)
PAIRS = COMMON + ["left", "right", "difference", "se", "equal_sample_payoffs", "sparse"]


def checksum(path: Path) -> str:
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def export(root: Path, meta: dict, rows: list) -> None:
    """Write both CSVs and publish a local completion record last."""
    summary = root / "actions.csv.tmp"
    paired = root / "pairs.csv.tmp"
    n_actions = n_pairs = 0
    with (
        summary.open("w", encoding="utf-8", newline="") as a,
        paired.open("w", encoding="utf-8", newline="") as p,
    ):
        actions = csv.DictWriter(a, fieldnames=ACTIONS)
        pairs = csv.DictWriter(p, fieldnames=PAIRS)
        actions.writeheader()
        pairs.writeheader()
        for phase, key, s, choice in rows:
            pos, profile, mode, hand, prior = key
            common = {
                "phase": phase,
                "table": meta["table"],
                "dealer": meta["dealer"],
                "position": pos,
                "seat": (pos + meta["dealer"]) % meta["table"],
                "profile": profile,
                "mode": mode,
                "hand": hand,
                "exact": meta["exact"],
                "indicator": meta["indicator"],
                "prior": prior,
                "n": s["n"],
                "draws": s["draws"],
                "frequency": s["frequency"],
                "effective": s["effective"],
                "population": s["population"],
                "resolved": s["n"],
                "unresolved": 0,
                "selection": encode(choice),
            }
            for name, stats in s["actions"].items():
                events = stats["events"]
                row = dict(common, action=name, **stats)
                row.update(
                    events=encode(events),
                    played=s["n"] - stats["canceled"],
                    requested=events.get("accepted", 0),
                    capacity_denied=0,
                    unavailable=events.get("unavailable", 0),
                    fallback=events.get("fallback", 0),
                )
                actions.writerow(row)
                n_actions += 1
            for names, (value, se) in s["pairs"].items():
                left, right = names.split("|")
                pairs.writerow(
                    dict(
                        common,
                        left=left,
                        right=right,
                        difference=value,
                        se=se,
                        equal_sample_payoffs=names in s["equal_pairs"],
                        sparse=s["effective"] < MIN_SAMPLE,
                    )
                )
                n_pairs += 1
    summary.replace(root / "actions.csv")
    paired.replace(root / "pairs.csv")
    files = ("metadata.json", "selection.json", "actions.csv", "pairs.csv")
    save(
        root / "complete.json",
        encode(
            {
                "schema_version": SCHEMA_VERSION,
                "action_rows": n_actions,
                "pair_rows": n_pairs,
                "sha256": {name: checksum(root / name) for name in files},
            }
        ),
    )
