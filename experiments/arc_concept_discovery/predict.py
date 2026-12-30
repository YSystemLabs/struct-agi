"""Blind inference. Each arm returns only its first demo-consistent, executable program."""
import argparse
import json
import random
from pathlib import Path

from language import COMPOSITES, SPACE, BASE, INDEX, Demonstrations, Image, expand
from prepare_arc import digest, dump
from reference import TARGET, old_result

BUDGETS = (18, 60, 78, 870)
PRIMARY = 78


def with_prefix(prefix):
    return tuple(dict.fromkeys((*prefix, *SPACE)))


def schedules(library):
    by_name = {term.name: term for term in COMPOSITES}
    terms = [by_name[name] for name in library["terms"]]
    remaining = [t for t in terms if t.name != TARGET]
    programs = [SPACE[INDEX[name]] for name in library["programs"]]
    arms = {"basic": BASE, "cold": SPACE, "concept": with_prefix(expand(terms)),
            "program": with_prefix(programs), "ablation": with_prefix(expand(remaining))}
    for seed in range(20):
        chosen = random.Random(seed).sample(COMPOSITES, len(terms))
        arms[f"random{seed:02}"] = with_prefix(expand(chosen))
    return arms


def solve(demos, grid, arms):
    """Cache pure answers per rule. A lookup still costs one logical trial per arm."""
    task, query = Demonstrations(demos), Image(grid)
    cache = {}
    result = {"hand": old_result(task, query)}
    for name, order in arms.items():
        result[name] = None
        for rank, p in enumerate(order, 1):
            if p not in cache:
                cache[p] = query.view(p.bg).apply(p) if task.fits(p) else None
            prediction = cache[p]
            if prediction is not None:
                result[name] = rank, p.name, prediction
                break
    return result


def predict(prompts, library, extra=None):
    arms = schedules(library)
    if extra:
        arms.update(extra)
    rows = {}
    for key, case in sorted(prompts.items()):
        if set(case) != {"demos", "query"}:
            raise ValueError("prompt must contain only demonstrations and an input")
        # Store only hashes of generated grids. A scorer can compare without publishing data.
        outputs = solve(case["demos"], case["query"], arms)
        rows[key] = {name: [res[0], res[1], digest(res[2])] if res else None
                     for name, res in outputs.items()}
    return dict(prompts=digest(prompts), library=digest(library),
                capacities={"hand": 30, **{n: len(v) for n, v in arms.items()}}, rows=rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("prompts", "library", "output"):
        ap.add_argument(key, type=Path)
    args = ap.parse_args()
    result = predict(json.loads(args.prompts.read_text()), json.loads(args.library.read_text()))
    dump(args.output, result)
    print("sealed predictions", len(result["rows"]), digest(result))
