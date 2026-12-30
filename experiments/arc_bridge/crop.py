"""Small, typed program family for empty ARC2 beams. No fitted color constants."""

from collections import Counter
from itertools import product

import common
from local_step2 import extract_cc_objects


def proposals(grid):
    """Map a short description to one prediction. Ambiguous extrema abstain."""
    for mode in ("top1", "top2", "zero"):
        bg = 0 if mode == "zero" else common.resolve_background_color(grid, mode)
        mask = [[int(cell != bg) for cell in row] for row in grid]
        pieces = extract_cc_objects(mask, 4)
        if not pieces:
            continue
        hist = [Counter(grid[r][c] for r, c in p) for p in pieces]
        total = sum(hist, Counter())
        rare = {c for c in total if total[c] == min(total.values())}
        commonest = {c for c in total if total[c] == max(total.values())}
        values = {
            "area": [sum(h.values()) for h in hist],
            "colors": [len(h) for h in hist],
            "nonmodal": [sum(h.values()) - max(h.values()) for h in hist],
            "rare": [sum(h[c] for c in rare) for h in hist],
            "frequent": [sum(h[c] for c in commonest) for h in hist],
        }
        for (metric, scores), pick in product(values.items(), (max, min)):
            target = pick(scores)
            if scores.count(target) != 1:
                continue
            bbox = common.bbox_from_pixels(pieces[scores.index(target)])
            name = f"{mode}/cc4/{pick.__name__}({metric})/crop"
            yield name, tuple(map(tuple, common.crop_grid(grid, bbox)))


def synthesize(train, query):
    """Order is fixed. A program must reproduce every training output exactly."""
    if not train or any(len(ex.output) > len(ex.image.grid) or
                        len(ex.output[0]) > len(ex.image.grid[0]) or
                        (len(ex.output), len(ex.output[0])) == common.grid_shape(ex.image.grid)
                        for ex in train):
        return [], None, 0
    rules = None
    for ex in train:
        matches = [k for k, v in proposals(ex.image.grid) if v == ex.output]
        rules = matches if rules is None else [k for k in rules if k in matches]
        if not rules:
            return [], None, 0
    applicable = dict(proposals(query.grid))
    choices = [(key, applicable[key]) for key in rules if key in applicable]
    if not choices:
        return [], None, 0
    name, output = choices[0]
    return [(True, output)], name, len({v for _, v in choices})
