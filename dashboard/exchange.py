"""Read the approved second review without changing the sealed v1 reader."""

import json
import sqlite3
from hashlib import sha256

from .data import ACTIONS, DATABASE, EVENTS, REVIEW

REPORT = DATABASE.parents[2] / "v6/refinement_02_review"
SEAL = "c8c12e94ebcff402ade75b6e30011ec789f6317da6edf2b85c8c67239310f6c0"
SOURCE = "refinement_02"
EXTRA = ("policy_train_n", "draws", "joint")


def overlay(snapshot: str) -> dict:
    """Verify the release chain before interpreting any comparison."""
    manifest = (REPORT / "review.json").read_bytes()
    if sha256(manifest).hexdigest() != SEAL:
        raise ValueError("Unverified exchange review")
    review = json.loads(manifest)
    if review["inputs"]["snapshot"] != snapshot or review["inputs"]["review"] != REVIEW:
        raise ValueError("Wrong baseline for exchange review")
    name = "browser_overlay.json"
    payload = (REPORT / name).read_bytes()
    if sha256(payload).hexdigest() != review["files"][name]:
        raise ValueError("Unverified exchange data")
    data = json.loads(payload)
    if (
        data["schema"] != "exchange02"
        or data["frozen"] != review["frozen"]
        or data["mode"] != "B"
        or data["actions"] != list(ACTIONS["B"])
        or data["events"] != list(EVENTS)
        or data["fields"] != ["draws", "sample", "joint", "comparison"]
    ):
        raise ValueError("Incompatible exchange schema")
    return data["parts"]


def refine(row: sqlite3.Row, update: list) -> dict:
    """Replace the active review and sample, keeping the original mass fixed."""
    draws, sample, joint, result = update
    fields = ("table", "position", "profile", "mode", "hand", "prior")
    accepted = result["accepted"]
    action = result["final_action"]
    if (
        tuple(result[k] for k in fields) != row[:6]
        or row["mode"] != "B"
        or row["prior"] == "all"
        or row["entry"] != "enter"
        or row["action"] != result["current_action"]
        or row["status"] == "accepted"
        or accepted != (result["proposal_status"] == "accepted")
        or action != ("H3" if accepted else row["action"])
        or (accepted and row["action"] != "keep")
        or result["recommendation_source"]
        != (SOURCE if accepted else row["recommendation_source"])
        or result["metrics_source"] != SOURCE
        or draws != result["draws"]
        or not sample
        or not sample[0] == result["effective"] == result["fresh_validation_n"]
    ):
        raise ValueError(f"Inconsistent exchange decision {row[:6]}")
    return {
        "action": action,
        "declare_plan": action,
        "level": result["final_level"],
        "entry_level": result["final_entry_level"],
        "train_n": result["fresh_train_n"],
        "training_fallback": result["fresh_training_missing"],
        "validation_n": sample[0],
        "metrics_frequency": result["fresh_frequency"],
        "status": result["proposal_status"],
        "proposal": result["candidate"],
        "fresh_sample": sample,
        "draws": draws,
        "joint": joint,
        **{
            key: result[key]
            for key in (
                "recommendation_source",
                "metrics_source",
                "policy_train_n",
                "fresh_train_n",
                "fresh_validation_n",
                "opposed",
                "needs_review",
                "paired_gain",
                "paired_gain_se",
                "gain_lower",
                "gain_upper",
            )
        },
    }
