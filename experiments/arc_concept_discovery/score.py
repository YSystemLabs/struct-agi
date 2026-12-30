"""Score previously sealed single-shot predictions. No candidate search here."""
import argparse
import json
from pathlib import Path
from statistics import mean

from language import SPACE, INDEX
from predict import BUDGETS, PRIMARY
from prepare_arc import digest, dump

METHODS = ("basic", "cold", "program", "concept", "ablation", "hand")


def avg(xs):
    return round(mean(xs), 4) if xs else None


def result(output, reference, budget, capacity):
    if not output or output[0] > budget:
        return dict(hit=False, trials=min(budget, capacity), cost=budget+1, rule=None)
    attempts, rule, predicted = output
    hit = predicted == reference
    return dict(hit=hit, trials=attempts, cost=attempts if hit else budget+1, rule=rule)


def statistics(rows, name, library):
    hits = [r for r in rows if r["hit"]]
    s = dict(n=len(rows), hits=len(hits), abstain=sum(r["rule"] is None for r in rows),
             attempts=sum(r["trials"] for r in rows), mean_trials=avg([r["trials"] for r in rows]),
             mean_cost=avg([r["cost"] for r in rows]))
    if name in METHODS and name != "hand":
        rules = [SPACE[INDEX[r["rule"]]] for r in hits]
        # Four selection tokens: background, CC, arg-extremum, crop.
        nodes = [p.term.nodes for p in rules]
        full = [4+x for x in nodes]
        compressed, definitions = list(full), 0
        if name in ("concept", "program"):
            if name == "concept":
                definitions = 5*len(library["terms"])
                compressed = [5 if p.term.name in library["terms"] else size
                              for p, size in zip(rules, full)]
            else:
                definitions = 9*len(library["programs"])
                compressed = [1 if p.name in library["programs"] else size
                              for p, size in zip(rules, full)]
        s.update(mean_ast_nodes=avg(nodes), plain_tokens=sum(full),
                 definition_tokens=definitions, with_library_tokens=sum(compressed)+definitions,
                 mean_inline_tokens=avg(compressed))
    return s


def compare(by_id, control, variant="concept"):
    gained, lost, together = [], [], []
    for key, row in by_id.items():
        a, b = row[variant], row[control]
        if a["hit"] and b["hit"]:
            together.append((a["trials"], b["trials"]))
        elif a["hit"]:
            gained.append(key)
        elif b["hit"]:
            lost.append(key)
    old = sum(r[control]["cost"] for r in by_id.values())
    new = sum(r[variant]["cost"] for r in by_id.values())
    return dict(gained=gained, lost=lost, shared=len(together),
                shared_variant=avg([a for a, b in together]),
                shared_control=avg([b for a, b in together]),
                cost_drop=round((old-new)/old, 6))


def summarize(rows, library):
    if not rows:
        return {}
    stats = {name: statistics([r[name] for r in rows.values()], name, library)
             for name in next(iter(rows.values()))}
    rnd = [v for k, v in stats.items() if k.startswith("random")]
    random_hits = [s["hits"] for s in rnd]
    return dict(by_arm=stats,
                random=dict(mean=avg(random_hits), low=min(random_hits), high=max(random_hits),
                            ge=sum(h >= stats["concept"]["hits"] for h in random_hits),
                            mean_cost=avg([s["mean_cost"] for s in rnd])),
                paired={k: compare(rows, k) for k in METHODS if k != "concept"})


def judge(summary):
    pair = [summary["paired"][k] for k in ("cold", "program")]
    more = all(len(p["gained"]) > len(p["lost"]) for p in pair)
    cheaper = all(len(p["gained"]) >= len(p["lost"]) and p["cost_drop"] >= .10
                  for p in pair)
    small = summary["by_arm"]["concept"]["n"] < 20 or any(
        len(p["gained"]) == 1 for p in pair)
    return dict(wins_on_both=more, cost_gate=cheaper,
                outcome="insufficient" if not (more or cheaper)
                else "signal_only" if small else "pass")


def score(sealed, answers, library, strata=None):
    if set(sealed["rows"]) != set(answers) or sealed["library"] != digest(library):
        raise ValueError("prediction, label IDs or library mismatch")
    if strata is not None and set(strata) != set(answers):
        raise ValueError("strata mismatch")
    hashes = {k: digest(v) for k, v in answers.items()}
    report = dict(predictions=digest(sealed), labels=digest(answers), budgets={})
    for budget in BUDGETS:
        rows = {k: {name: result(output, hashes[k], budget, sealed["capacities"][name])
                    for name, output in outputs.items()} for k, outputs in sealed["rows"].items()}
        report["budgets"][str(budget)] = summarize(rows, library)
        if budget == PRIMARY:
            report["cases"] = {k: {n: r[n] for n in METHODS} for k, r in rows.items()}
            if strata is None:
                report["decision"] = judge(report["budgets"][str(PRIMARY)])
            else:
                groups = {r["family"] for r in strata.values()}
                subsets = {g: [k for k, v in strata.items() if v["family"] == g] for g in groups}
                subsets["offmode_conflict"] = [
                    k for k, v in strata.items() if v["family"] == "offmode" and v["least_conflict"]]
                for seed in sorted({r["seed"] for r in strata.values()}):
                    subsets[str(seed)] = [k for k, v in strata.items() if v["seed"] == seed]
                report["strata"] = {g: summarize({k: rows[k] for k in keys}, library)
                                    for g, keys in subsets.items()}
    return report


def read(path):
    return json.loads(path.read_text())


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    for key in ("predictions", "answers", "library", "output"):
        ap.add_argument(key, type=Path)
    ap.add_argument("--strata", type=Path)
    a = ap.parse_args()
    report = score(read(a.predictions), read(a.answers), read(a.library),
                   read(a.strata) if a.strata else None)
    dump(a.output, report)
    print(a.output.name, report.get("decision", "controlled tasks"))
    for b, x in report["budgets"].items():
        print(b, {m: x["by_arm"][m]["hits"] for m in METHODS}, x["random"])
