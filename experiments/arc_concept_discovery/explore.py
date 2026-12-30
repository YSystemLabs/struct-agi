"""Post-hoc E1. No changes to the P1 learner, tests, priorities or primary scores."""
from pathlib import Path
from collections import Counter
import argparse

from language import ATOMS, BACKGROUND, COMPOSITES, SPACE, Demonstrations, expand
from make_control import make
from predict import PRIMARY, predict, with_prefix
from prepare_arc import DEV, digest, dump
from score import compare, read, result, statistics

NEW_SEEDS = (31001, 31002, 31003)


def residual(library, ignored=None):
    def support(term):
        return set(library["term_support"].get(term, ())) - {ignored}

    covered = set().union(*(support(t) for t in ATOMS))
    base = sorted(covered)
    history = []
    while len(history) < 3:
        order = sorted((t.name for t in COMPOSITES if len(support(t.name)) >= 2),
                       key=lambda n: (-len(support(n)-covered), -len(support(n)), n))
        if not order or not (support(order[0])-covered):
            break
        name = order[0]
        history.append(dict(name=name, added=sorted(support(name)-covered)))
        covered.update(support(name))
    return dict(base=base, steps=history, total=sorted(covered))


def diagnose(prompts, answers, original):
    """Oracle bounds. These data must not become inputs to prediction."""
    diagnostics = {}
    for k, case in prompts.items():
        all_pairs = case["demos"] + [dict(input=case["query"], output=answers[k])]
        task = Demonstrations(all_pairs)
        modes = [{b for b in BACKGROUND if any(
            r.crop == y for r in image.view(b).regions)} for image, y in task.items]
        same = set.intersection(*modes)
        exact = [p for p in SPACE if p.bg in same and task.fits(p)]
        if not all(modes):
            reason = "no_region"
        elif not same:
            reason = "no_shared_background"
        elif not exact:
            reason = "no_selector"
        elif original["cases"][k]["concept"]["hit"]:
            reason = "solved"
        else:
            reason = "budget_or_order"
        diagnostics[k] = dict(stage=reason, missing_demo=not all(modes[:-1]),
                              missing_query=not modes[-1], n_exact=len(exact),
                              shared_bg=sorted(same))
    return dict(counts=dict(Counter(row["stage"] for row in diagnostics.values())),
                cases=diagnostics)


def extra_arms(library):
    by_name = {t.name: t for t in COMPOSITES}
    chosen = [s["name"] for s in residual(library)["steps"]]
    filled = list(dict.fromkeys(chosen + library["terms"]))[:3]
    return {k: with_prefix(expand([by_name[x] for x in terms]))
            for k, terms in (("marginal", chosen), ("filled", filled))}


def evaluate(sealed, labels, library, meta):
    methods = ("cold", "concept", "program", "marginal", "filled")
    rows = {k: {m: result(row[m], digest(labels[k]), PRIMARY, sealed["capacities"][m])
                for m in methods} for k, row in sealed["rows"].items()}

    def summary(group):
        return dict(arms={m: statistics([r[m] for r in group.values()], m, library)
                          for m in methods},
                    comparison={m: compare(group, "cold", m) for m in ("marginal", "filled")})

    groups = {}
    if meta:
        for field in ("seed", "family"):
            for value in sorted({x[field] for x in meta.values()}):
                groups[str(value)] = summary({k: r for k, r in rows.items()
                                              if meta[k][field] == value})
        groups["offmode_conflict"] = summary({k: r for k, r in rows.items()
            if meta[k]["family"] == "offmode" and meta[k]["least_conflict"]})
    return dict(all=summary(rows), groups=groups)


def run(root):
    lib = read(root / "library.json")
    extra = extra_arms(lib)
    out = root / "exploratory"
    make(out / "fresh", NEW_SEEDS)
    results = dict(fit=residual(lib), delete_one={k: residual(lib, k) for k in sorted(DEV)})
    for name, path in (("fresh", out / "fresh"), ("arc", root / "arc"),
                       ("control", root / "control")):
        sealed = predict(read(path / "prompts.json"), lib, extra)
        dump(out / f"{name}-predictions.json", sealed)
        meta = read(path / "strata.json") if name != "arc" else None
        results[name] = evaluate(sealed, read(path / "answers.json"), lib, meta)
    arc = root / "arc"
    results["oracle"] = diagnose(read(arc / "prompts.json"), read(arc / "answers.json"),
                                 read(root / "arc-scores.json"))
    dump(out / "evidence.json", results)
    return results


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("run_folder", type=Path)
    e = run(ap.parse_args().run_folder)
    print(e["fit"], e["oracle"]["counts"])
    for name in ("arc", "control", "fresh"):
        print(name, {k: v["hits"] for k, v in e[name]["all"]["arms"].items()})
