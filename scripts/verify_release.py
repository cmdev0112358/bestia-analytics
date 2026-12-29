"""Verify release fingerprints and reconstruct the campaign plan without sampling."""

import argparse
import importlib
import json
import sqlite3
import sys
import zlib
from dataclasses import asdict
from hashlib import file_digest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def verify_file(name: str, expected: str) -> None:
    with (ROOT / name).open("rb") as stream:
        actual = file_digest(stream, "sha256").hexdigest()
    if actual != expected:
        raise ValueError(f"Fingerprint mismatch for {name}")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--outputs", action="store_true", help="Check rebuilt files too"
    )
    args = parser.parse_args()
    sys.path[:0] = [str(ROOT), str(ROOT / "src")]
    web = json.loads((ROOT / "web_release.json").read_bytes())
    verify_file("science/reference.json", web["science/reference.json"])
    ref = json.loads((ROOT / "science/reference.json").read_bytes())
    for name, signature in ref["sources"].items():
        verify_file(name, signature)
        module = name.removeprefix("src/").removesuffix(".py").replace("/", ".")
        source = importlib.import_module(module.removesuffix(".__init__")).__file__
        if not source or Path(source).resolve() != ROOT / name:
            raise ImportError(f"Wrong import location for {name}")
    for name, signature in ref["artifacts"].items():
        # Only the web packager and worker have a separate presentation release.
        if name in ("web_app.py", "docs/sw.js"):
            signature = web[name]
        generated = name.startswith("results/") or name == "exchange02/diagnostic.json"
        if args.outputs or not generated:
            verify_file(name, signature)
    import web_app

    if web_app.service_worker(ROOT / "docs") != (ROOT / "docs/sw.js").read_bytes():
        raise ValueError("Published assets differ from the sealed service worker")
    for folder in ("refinement", "exchange02"):
        seal = (ROOT / folder / "selection.sha256").read_text("ascii").strip()
        verify_file(f"{folder}/selection.json", seal)
    print("Source files, imports and release fingerprints verified.")
    for key, actual in (
        ("python", sys.version),
        ("sqlite", sqlite3.sqlite_version),
        ("zlib", zlib.ZLIB_RUNTIME_VERSION),
    ):
        if actual != ref[key]:
            raise SystemExit(f"Exact replay expects {key} {ref[key]}. Found {actual}.")

    import run_campaign as rc
    from bestia.sampling import digest

    manifest = {
        "format": 1,
        "launcher": ref["sources"]["run_campaign.py"],
        "design": asdict(rc.CAMPAIGN),
        "batches": {
            job.name: digest(rc.settings(job, rc.CAMPAIGN)[1]) for job in rc.GRID
        },
    }
    if (
        digest(manifest)
        != ref["artifacts"]["results/v6/final_campaign_02/campaign.json"]
    ):
        raise ValueError("Original campaign plan mismatch")
    print(f"Verified the original {len(rc.GRID)} batch configurations.")


if __name__ == "__main__":
    main()
