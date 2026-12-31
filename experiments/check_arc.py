"""Cross-check ARC study inputs and run each offline test suite in isolation."""

import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STUDIES = ("arc_bridge", "arc_concept_discovery", "arc_distinctions", "arc_growth", "arc_feedback")


def read(path):
    return json.loads((ROOT / path).read_text(encoding="utf-8"))


def check_inputs():
    appendix = read("multi_preorder_minimal_validation/appendix_a_tasks.v0_9.json")
    legacy = read("arc_concept_discovery/legacy_ids.json")
    for group in ("primary_tasks", "reserve_tasks", "explicit_exclusions"):
        if legacy[group] != [row["task_id"] for row in appendix[group]]:
            raise ValueError(f"P1 differs from v0.9 in {group}")

    ids = read("arc_distinctions/exclusions.json")
    if sorted(ids["prior"]) != sorted(legacy["primary_tasks"] + legacy["reserve_tasks"]):
        raise ValueError("D1 must exclude all 25 discovery tasks")
    if sorted(ids["excluded"]) != sorted(legacy["explicit_exclusions"]):
        raise ValueError("D1 exclusions differ from P1")
    if len(ids["diagnostic"]) != 33 or len(set().union(*ids.values())) != 61:
        raise ValueError("Expected 61 distinct held-back IDs including 33 diagnostics")

    bridge = read("arc_bridge/snapshot.json")
    p1 = read("arc_concept_discovery/reference.json")
    d1 = read("arc_distinctions/reference.json")
    training = "arcprize/ARC-AGI-2@" + bridge["datasets"]["arcprize/ARC-AGI-2"] + "/data/training"
    growth = read("arc_growth/reference.json")
    if any(ref != training for ref in (p1["training"], d1["source"]["training"], growth["arc2"]["training"])):
        raise ValueError("ARC2 training revisions differ")
    recordings = read("arc_distinctions/traces.json")
    source = "MindyRenee/genesis-eval"
    if (recordings["recordings"] != bridge["traces"]
            or recordings["dataset"] != f"{source}@{bridge['datasets'][source]}"
            or recordings["dataset"] != growth["arc3"]):
        raise ValueError("ARC3 recordings differ between Bridge, D1 and G3")

    # F3 holds out different examples from the same source revisions as G3.
    grids = read("arc_feedback/grid-sources.json")
    for panel, source in (("concept", "conceptarc"), ("tama", "external")):
        entry = grids[panel]
        if growth[source] != f"{entry['source']}@{entry['rev']}":
            raise ValueError(f"G3 and F3 disagree on {panel} revision")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--growth-evidence", type=Path, help="Audit a complete G3–A10 evidence directory")
    parser.add_argument("--feedback-evidence", type=Path, help="Audit a complete F1–F7 evidence directory")
    args = parser.parse_args()
    evidence = {"arc_growth": args.growth_evidence, "arc_feedback": args.feedback_evidence}
    for path in evidence.values():
        if path is not None and not path.is_dir():
            parser.error(f"Missing evidence directory: {path}")
    check_inputs()
    # The experiments have script-local imports, including distinct crop.py and run.py.
    for study in STUDIES:
        print(f"\n{study}", flush=True)
        subprocess.run(
            [sys.executable, "-B", "-m", "unittest", "discover", "-s", "."],
            cwd=ROOT / study, check=True,
        )
        if evidence.get(study) is not None:
            subprocess.run(
                [sys.executable, "-B", "run.py", "--verify", str(evidence[study].resolve())],
                cwd=ROOT / study, check=True,
            )
    print("ARC study inputs and offline tests passed.")


if __name__ == "__main__":
    main()
