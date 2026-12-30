"""ARC2 train-pair leave-one-out. Keep v0.9 untouched, including its ranking."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from dataclasses import dataclass, replace
from hashlib import sha256
from itertools import zip_longest
from pathlib import Path
from statistics import mean

from rewrite import Partition

BASE = Path(__file__).resolve().parents[1] / "multi_preorder_minimal_validation"
sys.path.insert(0, str(BASE))  # The frozen experiment uses script-local imports.
import common
import configs
import methods as m
import templates as tpl
import crop
sys.path.pop(0)

A = configs.load_appendix_a(BASE / "appendix_a_tasks.v0_9.json")
B = configs.load_appendix_b(BASE / "appendix_b_config.v0_9.json")
OBJECTIVE = tpl.resolve_train_objective_proxy(B)
RAW, MULTI = "raw_local_feature_clustering", "multi_preorder"
HYPOTHESES = {k: m.build_method_hypotheses(B, k) for k in (RAW, MULTI)}
ARMS = {"raw": (RAW, True), "multi": (MULTI, True),
        "raw_split": (RAW, False), "multi_split": (MULTI, False)}


def freeze(grid):
    return tuple(map(tuple, grid))


@dataclass(frozen=True)
class Program:
    h: m.MethodHypothesis
    merge: bool
    key: tpl.CandidateKey


def signatures(objects):
    """Count v0.9 incident relations without materializing the dense edge list.

    A symmetric relation contributes two directed edges. Containment is
    directed, and counts at both endpoints. Components have disjoint pixels.
    """
    alignment = [(*o.bbox, o.attrs["center_row"], o.attrs["center_col"]) for o in objects]
    alignment_counts = [Counter(col) for col in zip(*alignment)]
    shapes = [common.normalize_pixels(o.pixels) for o in objects]
    frequencies = Counter(shapes)
    owner = {p: o.id for o in objects for p in o.pixels}
    counts = {o.id: Counter() for o in objects}
    for obj, attrs, shape in zip(objects, alignment, shapes):
        adjacent = {owner.get((r + dr, c + dc)) for r, c in obj.pixels
                    for dr, dc in m.DIRECTIONS_4} - {None, obj.id}
        row = counts[obj.id]
        row["adjacency"] = 2 * len(adjacent)
        row["repeat"] = 2 * (frequencies[shape] - 1)
        row["alignment"] = 2 * sum(freq[v] - 1 for freq, v in zip(alignment_counts, attrs))
        top, left, bottom, right = obj.bbox
        if top == bottom and left == right:
            continue
        for other in objects:
            r, c, rr, cc = other.bbox
            if obj is not other and top <= r and left <= c and bottom >= rr and right >= cc:
                row["containment"] += 1
                counts[other.id]["containment"] += 1
    return {k: tuple(sorted((+v).items())) for k, v in counts.items()}


class Image:
    """Input-only memoization. Cache by actual partition, not parameter name."""

    def __init__(self, grid):
        self.grid = grid
        self._features = {}
        self._parts = {}
        self._views = {}
        self._predictions = {}

    def parts(self, h, merge):
        if (h, merge) not in self._parts:
            bg = common.resolve_background_color(self.grid, h.bg_mode)
            if (bg, h.r) not in self._features:
                cells = common.foreground_cells(self.grid, bg)
                self._features[bg, h.r] = {
                    p: m._compute_cell_features(self.grid, p, bg, h.r, B) for p in cells
                }
            features = self._features[bg, h.r]
            components = m._cluster_feature_cells(
                self.grid, list(features), features, h, B, h.method_name == RAW
            )
            merged = m._merge_adjacent_same_color_components(self.grid, components)
            for flag, groups in ((False, components), (True, merged)):
                self._parts[h, flag] = bg, tuple(tuple(sorted(g)) for g in groups)
        return self._parts[h, merge]

    def view(self, h, merge):
        part = self.parts(h, merge)
        if part not in self._views:
            bg, groups = part
            # A common id prefix preserves the frozen tie order within an image.
            objects = [common.make_object(f"obj:{i}", set(g), self.grid)
                       for i, g in enumerate(groups)]
            plan = m.SegmentationPlan(h.plan_id, h.method_name, objects, [], bg)
            ctx = m.PairContext(0, self.grid, [], h, plan, bg or 0,
                                m.resolve_color_roles(self.grid, bg, objects))
            ctx.relation_signature_cache.update(signatures(objects))
            self._views[part] = ctx
        return self._views[part]

    def predict(self, p):
        k = self.parts(p.h, p.merge), p.key
        if k not in self._predictions:
            ctx = self.view(p.h, p.merge)
            # A failed selector is distinct from a valid all-background grid.
            valid = m.select_object(ctx, p.key.selector) is not None
            grid, _, _ = tpl.evaluate_candidate_key(ctx, p.key)
            self._predictions[k] = valid, freeze(grid)
        return self._predictions[k]


class Example:
    """Training-only wrapper. Targets are never a property of Image."""

    def __init__(self, image, output):
        self.image, self.output = image, freeze(output)
        self.keys = {}
        self.scores = {}

    def enumerate(self, h, merge):
        part = self.image.parts(h, merge)
        if part not in self.keys:
            ctx = replace(self.image.view(h, merge), output_grid=list(map(list, self.output)))
            self.keys[part] = tpl.enumerate_exact_pair_candidates(ctx, B)
        return self.keys[part]

    def score(self, p):
        k = self.image.parts(p.h, p.merge), p.key
        if k not in self.scores:
            valid, pred = self.image.predict(p)
            self.scores[k] = valid and pred == self.output, common.pixel_accuracy(pred, self.output)
        return self.scores[k]


def rank(p, train):
    """v0.9's sigma includes all h parameters and literal key parameters.
    For this grid of hypotheses, (h, key) is already unique before ranking.
    No object/edge-count buckets are needed for breaking ties.
    """
    exacts, accs = zip(*(ex.score(p) for ex in train))
    exact, acc = mean(exacts), mean(accs)
    residual = tpl._residual_loss(exact, acc, OBJECTIVE)
    pc = tpl._program_complexity(p.key, OBJECTIVE)
    hc = tpl._hypothesis_complexity(p.h, OBJECTIVE)
    score = tpl._train_j_score(residual, pc, hc, OBJECTIVE)
    c = tpl.CandidateExplanation(
        p.h, p.key.selector, p.key.template, p.key.render, p.key.params,
        tpl.normalize_theta(p.key, train[0].image.view(p.h, p.merge)),
        (p.h.plan_id,), (p.h, p.key), exact, acc, residual, pc, hc, score
    )
    return tpl._candidate_rank_key(c, B) if acc > 0 else None


def fit(train, method, merge, factor=1):
    ranked = []
    for h in HYPOTHESES[method]:
        keys = set().union(*(ex.enumerate(h, merge) for ex in train))
        for key in sorted(keys, key=tpl._candidate_key_sort_key):
            p = Program(h, merge, key)
            order = rank(p, train)
            if order is not None:
                ranked.append((order, p))
    ranked.sort(key=lambda item: item[0])
    cap = int(B.search_bounds["candidate_program_cap_per_fold"])
    return [p for _, p in ranked[:cap * factor]]


def audit(image):
    """Compare both families for every radius, threshold and background."""
    results = []
    for mode in B.global_constants["background_modes"]:
        hs = [h for group in HYPOTHESES.values() for h in group if h.bg_mode == mode]
        before = len({image.parts(h, False) for h in hs})
        after = len({image.parts(h, True) for h in hs})
        results.append((before, after))
    return results


def probes(train):
    for i, ex in enumerate(train):
        grid = ex.image.grid
        bg = common.resolve_background_color(grid, "top1")
        # No label or claim of equivariance. These are distinguishing inputs.
        yield f"pad-{i}", Image(common.pad_grid(grid, 1, bg))
        yield f"mirror-{i}", Image([row[::-1] for row in grid])
        edited = [row[:] for row in grid]
        cells = common.foreground_cells(grid, bg)
        if cells:
            r, c = cells[0]
            edited[r][c] = bg
            yield f"erase-{i}", Image(edited)


def column(image, pool):
    return tuple(image.predict(p) for p in pool)


def primary_policy(train, query, wide):
    """Select at most two different outputs. Only an empty beam triggers synthesis."""
    if not wide:
        return crop.synthesize(train, query)
    values = column(query, wide)
    groups = Partition.start(len(wide)).observe(values)
    return tuple(values[i] for i in groups.representatives[:2]), None, 0


def predict(train_pairs, input_grid):
    """Public inference function. Preserve the slot of a failed selector as None."""
    if not train_pairs:
        raise ValueError("at least one demonstration is required")
    train = [Example(Image(p["input"]), p["output"]) for p in train_pairs]
    wide = fit(train, *ARMS["multi"], factor=2)
    choices, name, _ = primary_policy(train, Image(input_grid), wide)
    return {"outputs": [list(map(list, grid)) if valid else None for valid, grid in choices],
            "fallback_rule": name}


def choose(train, query):
    """Return predictions and diagnostics. No held-out target argument."""
    wide = fit(train, *ARMS["multi"], factor=2)
    cap = int(B.search_bounds["candidate_program_cap_per_fold"])
    arms = {k: wide[:cap] if k == "multi" else fit(train, *params)
            for k, params in ARMS.items()}
    pool = [p for pair in zip_longest(arms["multi"], arms["multi_split"])
            for p in pair if p is not None]
    aliases = Partition.start(len(pool))
    for ex in train:
        aliases = aliases.observe(column(ex.image, pool))
    probe, tested = aliases.best_probe(
        (name, column(img, pool)) for name, img in probes(train)
    ) if aliases.unresolved else (None, aliases)

    # Probe comparisons do not change the top-1 anchor. Reopen all
    # aliases on the actual input as a separate, label-free strong control.
    outputs = column(query, pool)
    opened = tested.observe(outputs)
    distinct = Partition.start(len(pool)).observe(outputs)
    attempts = {k: column(query, arm[:1]) for k, arm in arms.items()}
    attempts["multi_two"] = column(query, arms["multi"][:2])
    for name, indices in (
        ("paired", range(len(pool))), ("train_only", aliases.representatives),
        ("one_probe", tested.representatives), ("reopen", distinct.representatives)
    ):
        attempts[name] = tuple(outputs[i] for i in indices[:2])
    old = Partition.start(len(wide))
    for ex in train:
        old = old.observe(column(ex.image, wide))
    attempts["wide_train"] = column(query, [wide[i] for i in old.representatives[:2]])
    old_outputs = column(query, wide)
    old_distinct = Partition.start(len(wide)).observe(old_outputs)
    attempts["wide_query"] = tuple(old_outputs[i] for i in old_distinct.representatives[:2])
    # Only an empty original beam can activate the new grammar.
    policy, rule, alternatives = primary_policy(train, query, wide)
    attempts["extend"] = policy[:1]
    attempts["extend_two"] = policy
    meta = dict(rule=rule, alternatives=alternatives, wide_pool=len(wide),
                pool=len(pool), train_classes=len(aliases.blocks),
                probe=probe, tested_classes=len(tested.blocks),
                query_classes=len(opened.blocks), outputs=len(distinct.blocks),
                top1={key: rank(arm[0], train)[-1] if arm else None
                      for key, arm in arms.items()})
    return attempts, meta


def evaluate(task_id, pairs):
    examples = [Example(Image(p["input"]), p["output"]) for p in pairs]
    audit_rows = [row for ex in examples for row in audit(ex.image)]
    folds = []
    for i, held in enumerate(examples):
        train = examples[:i] + examples[i+1:]
        attempts, meta = choose(train, held.image)
        # Labels enter only here. A miss or missing candidate stays a failure.
        hits = {k: any(valid and pred == held.output for valid, pred in choices)
                for k, choices in attempts.items()}
        folds.append(dict(index=i, hit=hits, **meta))
    return dict(task=task_id, partitions=audit_rows, folds=folds)


def summarize(tasks):
    folds = [f for t in tasks for f in t["folds"]]
    rows = [r for t in tasks for r in t["partitions"]]
    outcomes = {}
    for arm in folds[0]["hit"]:
        outcomes[arm] = dict(
            exact=sum(f["hit"][arm] for f in folds),
            all_folds=sum(all(f["hit"][arm] for f in t["folds"]) for t in tasks),
            gains=sum(f["hit"][arm] and not f["hit"]["multi"] for f in folds),
            losses=sum(f["hit"]["multi"] and not f["hit"][arm] for f in folds),
        )
        if arm in ARMS:
            outcomes[arm]["empty"] = sum(f["top1"][arm] is None for f in folds)
    return dict(tasks=len(tasks), folds=len(folds), comparisons=len(rows),
                varied_before=sum(a > 1 for a, b in rows),
                varied_after=sum(b > 1 for a, b in rows),
                probe_splits=sum(f["tested_classes"] > f["train_classes"] for f in folds),
                further_splits=sum(f["query_classes"] > f["tested_classes"] for f in folds),
                totals={k: sum(f[k] for f in folds) for k in
                        ("pool", "wide_pool", "train_classes", "tested_classes", "query_classes", "outputs")},
                outcomes=outcomes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=common.REPO_ROOT / A.dataset_dir)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cohort", choices=("primary", "reserve"), default="primary")
    parser.add_argument("--predict", type=Path, help="JSON with train and input, no answer")
    args = parser.parse_args()
    if args.predict:
        data = json.loads(args.predict.read_text())
        common.write_json(args.output, predict(data["train"], data["input"]))
        return
    results, digest = [], sha256()
    cohort = ([(e.task_id, e.train_pairs) for e in A.primary_tasks] if args.cohort == "primary"
              else [(e["task_id"], e["train_pairs"]) for e in A.reserve_tasks])
    for task_id, pair_count in cohort:
        pairs = json.loads((args.data / f"{task_id}.json").read_text())["train"]
        if len(pairs) != pair_count:
            raise ValueError(f"Unexpected train count for {task_id}")
        digest.update(json.dumps([task_id, pairs], sort_keys=True).encode())
        result = evaluate(task_id, pairs)
        results.append(result)
        print(task_id, summarize([result])["totals"], flush=True)
    summary = summarize(results)
    print(json.dumps(summary, indent=2))
    common.write_json(args.output, dict(cohort=args.cohort, train_sha256=digest.hexdigest(),
                                       tasks=results, summary=summary))


if __name__ == "__main__":
    main()
