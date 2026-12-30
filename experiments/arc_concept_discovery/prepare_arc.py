"""Split public training examples into discovery, prompts and private scoring keys."""
import argparse
import hashlib
import json
from collections import Counter, defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
LEGACY = json.loads((HERE / "legacy_ids.json").read_text())
DEV = set(LEGACY["primary_tasks"] + LEGACY["reserve_tasks"])
EXCLUDED = set(LEGACY["explicit_exclusions"])


def digest(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def dump(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")) + "\n")


def load_bank(source):
    if source.is_dir():
        return {p.stem: json.loads(p.read_text())["train"] for p in source.glob("*.json")}
    raw = json.loads(source.read_text())
    return {k: v["train"] if isinstance(v, dict) else v for k, v in raw.items()}


def strict_crop(pair):
    src, goal = pair["input"], pair["output"]
    h, w = len(goal), len(goal[0])
    if h == len(src) and w == len(src[0]):
        return False
    return any(all(src[i + r][j:j+w] == goal[r] for r in range(h))
               for i in range(len(src)-h+1) for j in range(len(src[0])-w+1))


def eligible(demos):
    return bool(demos) and all(strict_crop(pair) for pair in demos)


def split(bank):
    if len(bank) != 1000 or not DEV | EXCLUDED <= bank.keys():
        raise ValueError("Require the pinned 1000 ARC-AGI-2 training IDs")
    dev = {k: bank[k] for k in sorted(DEV)}
    prompts, answers = {}, {}
    counts = Counter()
    for k in sorted(bank.keys() - DEV - EXCLUDED):
        demos = bank[k][:-1]
        if not eligible(demos):
            counts["ineligible" if demos else "no_demos"] += 1
            continue
        last = bank[k][-1]
        prompts[k] = dict(demos=demos, query=last["input"])
        answers[k] = last["output"]
        counts["eligible"] += 1
    known = defaultdict(set)
    for k, pairs in bank.items():
        for n, p in enumerate(pairs):
            known[digest(p["input"])].add((k, n))
    duplicates = {}
    for k, case in prompts.items():
        others = sorted(known[digest(case["query"])] - {(k, len(case["demos"]))})
        if others:
            duplicates[k] = others
    manifest = dict(ids_sha256=digest(sorted(bank)), dev_sha256=digest(dev),
                    excluded=sorted(EXCLUDED), scanned=len(bank)-len(DEV)-len(EXCLUDED),
                    gate=dict(counts), prompt_sha256=digest(prompts),
                    answers_sha256=digest(answers), duplicate_queries=duplicates,
                    used={k: digest(bank[k]) for k in sorted(DEV | prompts.keys())})
    return dev, prompts, answers, manifest


def prepare(source, out):
    dev, prompts, answers, manifest = split(load_bank(source))
    dump(out / "dev.json", dev)
    dump(out / "prompts.json", prompts)
    dump(out / "answers.json", answers)
    dump(out / "cohort.json", manifest)
    return manifest


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("training", type=Path)
    ap.add_argument("out", type=Path)
    args = ap.parse_args()
    m = prepare(args.training, args.out)
    print(m["gate"], "duplicate query input count", len(m["duplicate_queries"]))
