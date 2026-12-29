"""Regression checks for the released decision grid and scientific inputs."""

import gzip
import json
import re
from base64 import b64encode
from collections import Counter
from hashlib import sha256
from pathlib import Path

import bestia
import run_campaign as rc
import web_app
from bestia.sampling import digest, population
from dashboard.exchange import SEAL
from exchange02.design import total
from exchange02.worker import NAMES
from refinement.launch import specification

ROOT = Path(__file__).resolve().parents[1]
SITE = ROOT / "docs"
REFERENCE = json.loads((ROOT / "science/reference.json").read_bytes())


def test_public_sources_and_design() -> None:
    assert Path(bestia.__file__).resolve().parent == ROOT / "src/bestia"
    for name, fingerprint in REFERENCE["sources"].items():
        assert web_app.digest(ROOT / name) == fingerprint
    plans = []
    for package in ("refinement", "exchange02"):
        path = ROOT / package / "selection.json"
        plan = json.loads(path.read_bytes())
        assert web_app.digest(path) == digest(plan)
        assert digest(plan) == path.with_suffix(".sha256").read_text().strip()
        assert digest(plan) == REFERENCE["artifacts"][f"{package}/selection.json"]
        for name, fingerprint in plan["sources"].items():
            if name.endswith((".py", ".md")):
                assert web_app.digest(ROOT / name) == fingerprint
        plans.append(plan)
    first, second = plans
    spec = specification(first, False)
    assert (
        digest(spec) == REFERENCE["artifacts"]["results/v6/refinement_01/campaign.json"]
    )
    assert (
        digest(second)
        == REFERENCE["artifacts"]["results/v6/refinement_02/campaign.json"]
    )
    assert len(first["contexts"]) == 500 and len(second["items"]) == 888
    assert sum(len(item["histories"]) for item in second["items"]) == 2428
    original = len(rc.GRID) * rc.CAMPAIGN.size
    draws = (
        original * (rc.CAMPAIGN.train + rc.CAMPAIGN.validation),
        len(spec["allocations"]) * sum(spec["samples"]),
        total(second),
    )
    rounds = (draws[0] * rc.ARMS, draws[1] * rc.ARMS, draws[2] * len(NAMES))
    assert rounds == (467775000, 49500000, 92700000)
    assert sum(rounds) == 609975000


def test_static_shell() -> None:
    assert (SITE / ".nojekyll").read_bytes() == b""
    manifest = json.loads((SITE / "manifest.webmanifest").read_bytes())
    assert manifest["scope"] == manifest["start_url"] == manifest["id"] == "./"
    assert all((SITE / icon["src"]).is_file() for icon in manifest["icons"])
    worker = (SITE / "sw.js").read_text("utf8")
    web = json.loads((ROOT / "web_release.json").read_bytes())
    for path in ("science/reference.json", "web_app.py", "docs/sw.js"):
        assert web_app.digest(ROOT / path) == web[path]
    assert web_app.service_worker(SITE) == worker.encode()
    integrity = json.loads(re.search(r"const files = (.*);", worker)[1])
    assert set(integrity) == {*web_app.ASSETS, "data/index.json"}
    for name, expected in integrity.items():
        value = sha256((SITE / name).read_bytes()).digest()
        assert expected == "sha256-" + b64encode(value).decode()
    signature = web_app.digest(SITE / "data/index.json")
    assert signature == REFERENCE["artifacts"]["docs/data/index.json"]
    assert signature in (SITE / "store.js").read_text("utf8")


def test_piacentine_deck() -> None:
    cards = {
        f"assets/cards/{suit}-{rank:02}.png"
        for suit in ("denari", "coppe", "bastoni", "spade")
        for rank in range(1, 11)
    }
    assert cards == set(web_app.CARDS)
    assert cards <= set(web_app.ASSETS)
    assert len({web_app.digest(SITE / path) for path in cards}) == 40
    for path in cards:
        header = (SITE / path).read_bytes()[:24]
        assert header[:16] == b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
        assert int.from_bytes(header[16:20], "big") == 320
        assert int.from_bytes(header[20:24], "big") == 588


def test_decision_grid() -> None:
    index = json.loads((SITE / "data/index.json").read_bytes())
    assert index["schema"] == 2 and index["exchange_review"] == SEAL
    assert index["review"] == web_app.REVIEW and index["snapshot"] == web_app.SNAPSHOT
    assert set(index["parts"]) == {
        f"{job.table}-{job.position}-{job.profile}-{mode}"
        for job in rc.GRID
        for mode in "AB"
    }
    weights = {c.label: population().count(c) for c in population().classes}
    assert len(weights) == 105 and sum(weights.values()) == 365560
    columns = index["columns"]
    changes = []
    sources = Counter()
    updated = missing = decisions = 0
    expected_files = {*web_app.ASSETS, ".nojekyll", "sw.js", "data/index.json"}
    for key, (signature, size) in index["parts"].items():
        filename = f"data/{signature}.bin"
        expected_files.add(filename)
        payload = (SITE / filename).read_bytes()
        assert len(payload) == size and sha256(payload).hexdigest() == signature
        rows = json.loads(gzip.decompress(payload))
        _, position, _, mode = key.split("-")
        expected = ["all", *map(str, range(int(position)))]
        assert set(rows) == {
            f"{hand}:{prior}" for hand in weights for prior in expected
        }
        for history, values in rows.items():
            fresh = len(values) > len(columns)
            fields = columns + index["exchange_columns"] if fresh else columns
            row = dict(zip(fields, values, strict=True))
            assert row["population"] == weights[history.split(":")[0]]
            decisions += 1
            missing += row["validation_n"] == 0
            if fresh:
                assert mode == "B" and row["metrics_source"] == "refinement_02"
                updated += 1
            before, after = row["original_action"], row["action"]
            assert (after != before) == (row["status"] == "accepted")
            if after != before:
                assert row["gain_lower"] > 0.01
                if fresh:
                    assert (before, after) == ("keep", "H3")
                changes.append([key, history, before, after])
                sources[row["recommendation_source"]] += 1
    assert (decisions, missing, updated) == (205800, 5952, 2428)
    assert sources == {"refinement_01": 197, "refinement_02": 109}
    assert digest(sorted(changes)) == REFERENCE["replacement_digest"]
    assert expected_files == {
        p.relative_to(SITE).as_posix() for p in SITE.rglob("*") if p.is_file()
    }
