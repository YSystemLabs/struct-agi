"""Prepare blinded, disjoint ARC2 panels. Solver modules never import this file."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(Path(path).read_text())


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def dump(path, obj):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x") as f:
        json.dump(obj, f, sort_keys=True, separators=(",", ":"))
        f.write("\n")


def load(path):
    if path.is_dir():
        return {p.stem: read(p)["train"] for p in sorted(path.glob("*.json"))}
    return {k: v['train'] if isinstance(v, dict) else v for k, v in read(path).items()}


def shape(grid):
    return len(grid), len(grid[0])


def eligible(demos):
    return bool(demos) and all(shape(p["input"]) == shape(p["output"]) for p in demos)


def panel(key):
    return "dev" if sha256(("d1/"+key).encode("ascii")).digest()[0] % 4 == 0 else "confirm"


def prepare(source, out):
    out.mkdir(parents=True, exist_ok=False)
    bank, old = load(source), read(HERE / "exclusions.json")
    known = set(sum(old.values(), []))
    assert len(known) == 61 and known <= bank.keys() and len(bank) == 1000
    seen = defaultdict(list)
    for key, pairs in bank.items():
        for i, p in enumerate(pairs):
            seen[digest(p['input'])].append([key, i])
    prompts, answers = defaultdict(dict), defaultdict(dict)
    dup, skip = {}, Counter()
    for key in sorted(bank):
        if key in known and key not in old['diagnostic']:
            continue
        demos, query = bank[key][:-1], bank[key][-1]
        if key in old['diagnostic']:
            name = 'crop'
        elif not eligible(demos):
            skip['different_size' if demos else 'no_demo'] += 1
            continue
        elif len(other := seen[digest(query['input'])]) > 1:
            dup[key] = other
            continue
        else:
            name = panel(key)
        prompts[name][key] = dict(demos=demos, query=query['input'])
        answers[name][key] = query['output']
    info = dict(ids=digest(sorted(bank)), train=digest(bank), duplicates=dup, skipped=dict(skip), panels={})
    for name, p in prompts.items():
        a = answers[name]
        info['panels'][name] = dict(n=len(p), prompts=digest(p), answers=digest(a),
                                    demos=dict(Counter(str(len(r['demos'])) for r in p.values())))
        dump(out / (name+'.json'), p)
        dump(out / (name+'.labels.json'), a)
    dump(out / "split.json", info)
    return info


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument("training", type=Path)
    parser.add_argument("new_dir", type=Path)
    args = parser.parse_args()
    print(prepare(args.training, args.new_dir))
