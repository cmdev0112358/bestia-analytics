"""Regenerate the sealed static publication from verified scientific outputs."""

import gzip
import json
import re
import sqlite3
from base64 import b64encode
from hashlib import sha256
from itertools import groupby
from pathlib import Path

from dashboard.data import ACTIONS, DATABASE, EVENTS, REVIEW, open_database
from dashboard.exchange import EXTRA, SEAL, overlay, refine

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT / "docs"
SITE = ROOT / "results/site"
CARDS = tuple(
    f"assets/cards/{suit}-{column:02}.png"
    for suit in ("denari", "coppe", "bastoni", "spade")
    for column in range(1, 11)
)
ASSETS = (
    "index.html",
    "style.css",
    "app.js",
    "it.js",
    "cards.js",
    "model.js",
    "metrics.js",
    "store.js",
    "report.js",
    "manifest.webmanifest",
    "icon.svg",
    "192.png",
    "512.png",
    *CARDS,
)
FORMAT = 2
SNAPSHOT = "b803929455997004da3447a233099b0b0d57d431f8f8352ee0b35db3422dceef"


def encode(value: object) -> bytes:
    return json.dumps(value, separators=(",", ":"), allow_nan=False).encode()


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        result = sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(block)
    return result.hexdigest()


def write(path: Path, data: bytes) -> None:
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def export(db: sqlite3.Connection, folder: Path) -> dict:
    """Join only approved class/history keys, preserving v1 bytes elsewhere."""
    updates = overlay(SNAPSHOT)
    folder.mkdir(exist_ok=True, parents=True)
    rows = db.execute("SELECT * FROM decisions ORDER BY 1,2,3,4,5,6")
    columns = [field[0] for field in rows.description][6:]
    parts = {}
    count = previous = evaluated = accepted = 0
    for context, group in groupby(rows, lambda row: row[:4]):
        key = "-".join(map(str, context))
        changes = updates.pop(key, {})
        records = {}
        for row in group:
            history = f"{row['hand']}:{row['prior']}"
            values = list(row[6:])
            for index in (-1, -2):
                if values[index] is not None:
                    values[index] = json.loads(values[index])
            if history in changes:
                merged = dict(zip(columns, values, strict=True))
                merged.update(refine(row, changes.pop(history)))
                values = [merged[k] for k in (*columns, *EXTRA)]
                evaluated += 1
                accepted += merged["action"] != row["action"]
            records[history] = values
            count += 1
            previous += row["action"] != row["original_action"]
        if changes or len(records) != 105 * (context[1] + 1):
            raise ValueError(f"Incomplete partition {key}")
        payload = gzip.compress(encode(records), compresslevel=6, mtime=0)
        checksum = sha256(payload).hexdigest()
        write(folder / f"{checksum}.bin", payload)
        parts[key] = [checksum, len(payload)]
    if updates or (count, previous, evaluated, accepted, len(parts)) != (
        205800,
        197,
        2428,
        109,
        360,
    ):
        raise ValueError("Unexpected decision grid")
    index = {
        "schema": FORMAT,
        "review": REVIEW,
        "exchange_review": SEAL,
        "exchange_columns": EXTRA,
        "snapshot": SNAPSHOT,
        "columns": columns,
        "actions": ACTIONS,
        "events": EVENTS,
        "parts": parts,
    }
    write(folder / "index.json", encode(index))
    return index


def service_worker(folder: Path) -> bytes:
    """Version the shell and pin all its assets without rebuilding any data."""
    shell = [*ASSETS, "data/index.json"]
    # Recover the two placeholders from the sole, deployed worker source.
    worker = (SOURCE / "sw.js").read_text(encoding="utf-8")
    worker = re.sub(
        r'const shell = prefix \+ "[a-f0-9]{64}";',
        'const shell = prefix + "__VERSION__";',
        worker,
    )
    worker = re.sub(r"const files = .*?;", "const files = __SHELL__;", worker)
    if "__VERSION__" not in worker or "__SHELL__" not in worker:
        raise ValueError("Unexpected service worker format")
    integrity = {
        p: "sha256-" + b64encode(bytes.fromhex(digest(folder / p))).decode()
        for p in shell
    }
    version = sha256(worker.encode() + encode(integrity))
    worker = worker.replace("__VERSION__", version.hexdigest())
    worker = worker.replace("__SHELL__", json.dumps(integrity))
    return worker.encode()


def build() -> None:
    """Keep the original site intact and require a byte-identical rebuild."""
    if digest(DATABASE) != SNAPSHOT:
        raise ValueError("Unverified v1 database")
    SITE.mkdir(parents=True, exist_ok=False)
    folder = SITE / "data"
    with open_database() as db:
        index = export(db, folder)
    index_id = digest(folder / "index.json")
    reference = json.loads((ROOT / "science/reference.json").read_bytes())
    published_id = reference["artifacts"]["docs/data/index.json"]
    if index_id != published_id:
        raise ValueError("Dataset differs from the published index")
    files = {f"data/{value[0]}.bin" for value in index["parts"].values()}
    shell = [*ASSETS, "data/index.json"]
    (SITE / "assets/cards").mkdir(parents=True)
    for name in ASSETS:
        write(SITE / name, (SOURCE / name).read_bytes())
    write(SITE / "sw.js", service_worker(SITE))
    write(SITE / ".nojekyll", b"")
    files.update([*shell, "sw.js", ".nojekyll"])
    web = json.loads((ROOT / "web_release.json").read_bytes())
    if digest(SITE / "sw.js") != web["docs/sw.js"]:
        raise ValueError("The regenerated application shell differs from the release")
    for checksum, size in index["parts"].values():
        path = folder / f"{checksum}.bin"
        if path.stat().st_size != size or digest(path) != checksum:
            raise ValueError(f"Invalid regenerated partition {checksum}")
    actual = {p.relative_to(SITE).as_posix() for p in SITE.rglob("*") if p.is_file()}
    if actual != files:
        raise ValueError("Unexpected files in the regenerated site")
    print(f"Verified {len(files)} files in {SITE}")


if __name__ == "__main__":
    build()
