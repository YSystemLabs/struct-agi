"""Isolated hand-written comparison and target audit. Never imported by discover."""
from collections import Counter
from language import BACKGROUND, DIRECTION

# Canonical subtraction stores the sign-reversed form of the old statistic.
TARGET = "max(color)-sum(color)"
STATS = ("area", "colors", "nonmodal", "rare", "frequent")


def old_proposals(image):
    for bg in BACKGROUND:
        regions = image.view(bg).regions
        hists = [x.fields["color"] for x in regions]
        total = sum(hists, Counter())
        if not total:
            continue
        lo, hi = min(total.values()), max(total.values())
        scores = {
            "area": [sum(h.values()) for h in hists],
            "colors": [len(h) for h in hists],
            "nonmodal": [sum(h.values())-max(h.values()) for h in hists],
            "rare": [sum(v for c, v in h.items() if total[c] == lo) for h in hists],
            "frequent": [sum(v for c, v in h.items() if total[c] == hi) for h in hists],
        }
        for metric, values in scores.items():
            for direction in DIRECTION:
                extreme = (max if direction == "max" else min)(values)
                if values.count(extreme) == 1:
                    yield f"{bg}/{direction}/{metric}", regions[values.index(extreme)].crop


def old_result(task, query):
    options = {(f"{b}/{d}/{metric}"): i for i, (b, metric, d) in enumerate(
        ((b, m, d) for b in BACKGROUND for m in STATS for d in DIRECTION), 1)}
    for image, expected in task.items:
        matches = {k for k, v in old_proposals(image) if expected == v}
        options = {k: rank for k, rank in options.items() if k in matches}
    for key, grid in old_proposals(query):
        if key in options:
            return options[key], key, grid
    return None
