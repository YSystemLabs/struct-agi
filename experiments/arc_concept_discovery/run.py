"""Reproduce the private P1 run. Only standard library and local data."""
import argparse
import csv
from hashlib import sha256
from pathlib import Path

from prepare_arc import prepare, digest, dump
from discover import discover
from make_control import make
from predict import predict, PRIMARY
from score import score, read, METHODS
from explore import run as exploratory

HERE = Path(__file__).resolve().parent
OUTPUTS = ("arc/cohort.json", "library.json", "arc-predictions.json",
           "control-predictions.json", "arc-scores.json", "control-scores.json",
           "exploratory/arc-predictions.json", "exploratory/control-predictions.json",
           "exploratory/fresh-predictions.json", "exploratory/evidence.json")


def verify(path, expected):
    actual = digest(read(path))
    if actual != expected:
        raise ValueError(f"Mismatch at {path.name}: {actual} vs {expected}")
    print(f"Verified {path.name} {actual[:12]}", flush=True)


def check_protocol():
    for name in ("protocol", "exploratory"):
        doc = HERE / "docs" / (name + ".md")
        if sha256(doc.read_bytes()).hexdigest() != doc.with_suffix(".sha256").read_text().split()[0]:
            raise ValueError(f"Protocol has changed: {name}")


def export(out):
    data = read(out / "arc-scores.json")
    e = read(out / "exploratory/evidence.json")
    with (out / "arc-cases.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["task", "arm", "hit", "trials", "penalized_cost", "rule",
                         "oracle_stage", "programs_correct_on_every_example"])
        for key, cases in sorted(data["cases"].items()):
            diag = e["oracle"]["cases"][key]
            for arm in METHODS:
                x = cases[arm]
                writer.writerow([key, arm, int(x["hit"]), x["trials"], x["cost"],
                                 x["rule"], diag["stage"], diag["n_exact"]])
    with (out / "scores.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow(["track", "panel", "budget", "arm", "n", "hits", "abstentions",
                         "mean_trials", "mean_cost", "mean_ast", "plain_tokens",
                         "tokens_with_definitions"])

        def write(track, panel, budget, arms):
            for arm, row in sorted(arms.items()):
                writer.writerow([track, panel, budget, arm, row["n"], row["hits"],
                                 row["abstain"], row["mean_trials"], row["mean_cost"],
                                 row.get("mean_ast_nodes"), row.get("plain_tokens"),
                                 row.get("with_library_tokens")])

        for name in ("arc", "control"):
            report = read(out / (name + "-scores.json"))
            for budget, stats in report["budgets"].items():
                write("P1", name, budget, stats["by_arm"])
            for group, stats in report.get("strata", {}).items():
                write("P1", name + "/" + group, PRIMARY, stats["by_arm"])
        for name in ("arc", "control", "fresh"):
            write("E1", name, PRIMARY, e[name]["all"]["arms"])
            for group, stats in e[name]["groups"].items():
                write("E1", name + "/" + group, PRIMARY, stats["arms"])


def reproduce(training, out, expected):
    """Never overwrite a previous run. Reopen predictions only after checking the lock."""
    out.mkdir(parents=True, exist_ok=False)
    prepare(training, out / "arc")
    verify(out / OUTPUTS[0], expected[OUTPUTS[0]])
    library = discover(read(out / "arc/dev.json"))
    dump(out / "library.json", library)
    verify(out / "library.json", expected["library.json"])
    make(out / "control")
    for panel in ("arc", "control"):
        key = panel + "-predictions.json"
        dump(out / key, predict(read(out / panel / "prompts.json"), library))
        verify(out / key, expected[key])
    for panel in ("arc", "control"):
        labels = read(out / panel / "answers.json")
        strata = read(out / panel / "strata.json") if panel == "control" else None
        report = score(read(out / (panel + "-predictions.json")), labels, library, strata)
        key = panel + "-scores.json"
        dump(out / key, report)
        verify(out / key, expected[key])
    exploratory(out)
    for key in OUTPUTS[6:]:
        verify(out / key, expected[key])
    export(out)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--training", type=Path, help="official data/training or merged challenges JSON")
    ap.add_argument("--out", type=Path, help="new work directory")
    ap.add_argument("--verify-only", type=Path, help="verify an existing evidence directory")
    args = ap.parse_args()
    check_protocol()
    expected = read(HERE / "reference.json")["expected"]
    if args.verify_only and not (args.training or args.out):
        for key in OUTPUTS:
            verify(args.verify_only / key, expected[key])
    elif args.training and args.out and not args.verify_only:
        reproduce(args.training, args.out, expected)
    else:
        ap.error("select --verify-only DIR or --training PATH --out NEW_DIR")


if __name__ == "__main__":
    main()
