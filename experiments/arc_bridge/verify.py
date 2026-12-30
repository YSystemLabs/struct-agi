"""Reproduce the pinned experiments using local sources. No downloads or writes to baselines."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOCK = json.loads((HERE / "snapshot.json").read_text())


def check(name, payload):
    content = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode()
    actual = hashlib.sha256(content).hexdigest()
    if actual != LOCK["outputs"][name]:
        raise ValueError(f"mismatch in {name}: {actual}")
    print(f"OK {name} {actual[:12]}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--arc2", type=Path, help="ARC-AGI-2 data/training directory")
    parser.add_argument("--replays", type=Path, help="genesis-eval repository root")
    parser.add_argument("--fixture", action="store_true", help="BT11 fixture on PYTHONPATH")
    args = parser.parse_args()
    if not (args.arc2 or args.replays or args.fixture):
        parser.error("select one or more experiments")
    if args.arc2:
        with tempfile.TemporaryDirectory() as tmp:
            for name in ("primary", "reserve"):
                path = Path(tmp) / (name + ".json")
                subprocess.run([sys.executable, HERE / "arc2.py", "--data", args.arc2,
                                "--cohort", name, "--output", path],
                               check=True, stdout=subprocess.DEVNULL)
                check(name, json.loads(path.read_text()))
    if args.replays:
        from arc3 import run
        files = []
        for row in LOCK["traces"]:
            path = args.replays / row["path"]
            if hashlib.sha256(path.read_bytes()).hexdigest() != row["sha256"]:
                raise ValueError(f"unexpected recording: {path.name}")
            files.append(path)
        for warmup in (8, 16, 32, 64):
            check(f"replay-{warmup}", run(files, warmup))
    if args.fixture:
        from control import sweep
        check("control", sweep())


if __name__ == "__main__":
    main()
