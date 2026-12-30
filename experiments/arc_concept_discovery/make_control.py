"""Gold generator only. The learner never sees the family, seed or hidden objective."""
import argparse
from collections import Counter
import json
from pathlib import Path
import random

from prepare_arc import dump

SEEDS = (20261230, 20261231, 20270101)
FAMILIES = ("area", "colors", "range", "offmode")


def rectangle(rng):
    h, w = rng.randint(2, 7), rng.randint(2, 7)
    palette = rng.sample(range(1, 10), rng.randint(2, min(5, h*w)))
    weights = [rng.randint(1, 9) for _ in palette]
    flat = palette + rng.choices(palette, weights, k=h*w-len(palette))
    rng.shuffle(flat)
    return [flat[i:i+w] for i in range(0, h*w, w)]


def properties(grid):
    freq = sorted(Counter(v for row in grid for v in row).values())
    return dict(area=sum(freq), colors=len(freq), range=freq[-1]-freq[0],
                offmode=sum(freq[:-1]), least=freq[0], largest=freq[-1])


def draw(rng, family, direction):
    pick = max if direction == "max" else min
    while True:
        boxes = [rectangle(rng) for _ in range(4)]
        attrs = [properties(box) for box in boxes]
        values = [a[family] for a in attrs]
        if values.count(pick(values)) == 1:
            break
    selected = values.index(pick(values))
    # Each of four 7x7 slots is separated by at least one zero row/column.
    scene = [[0]*17 for _ in range(17)]
    for i, box in enumerate(boxes):
        y = 1 + i//2*8 + rng.randint(0, 7-len(box))
        x = 1 + i%2*8 + rng.randint(0, 7-len(box[0]))
        for j, row in enumerate(box):
            scene[y+j][x:x+len(row)] = row
    # Does the smallest color bin make a unique, different choice in this direction?
    least = [a["least"] for a in attrs]
    conflict = least.count(pick(least)) == 1 and least.index(pick(least)) != selected
    return {"input": scene, "output": boxes[selected]}, conflict


def make(out, seeds=SEEDS):
    rows = []
    for seed in seeds:
        rng = random.Random(seed)
        for family in FAMILIES:
            for direction in ("max", "min"):
                for _ in range(24):
                    demos = [draw(rng, family, direction)[0] for _ in range(3)]
                    test, conflict = draw(rng, family, direction)
                    meta = dict(family=family, direction=direction, seed=seed,
                                least_conflict=conflict)
                    rows.append((dict(demos=demos, query=test["input"]), test["output"], meta))
    random.Random(0).shuffle(rows)
    for i, key in enumerate(("prompts", "answers", "strata")):
        dump(out / f"{key}.json", {f"s{n:04d}": row[i] for n, row in enumerate(rows)})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("out", type=Path)
    make(ap.parse_args().out)
