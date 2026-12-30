"""Fit a fixed priority list using development tasks only."""
import argparse
import json
from collections import defaultdict
from pathlib import Path

from language import SPACE, COMPOSITES, Demonstrations, INDEX
from prepare_arc import DEV, digest, dump


def discover(dev):
    if set(dev) != DEV:
        raise ValueError("discovery requires exactly the original development tasks")
    term_votes, rule_votes = defaultdict(set), defaultdict(set)
    for key, pairs in sorted(dev.items()):
        task = Demonstrations(pairs)
        informative = {p.bg: task.discriminative(p.bg) for p in SPACE[:6]}
        for p in SPACE:
            if task.fits(p) and informative[p.bg]:
                term_votes[p.term.name].add(key)
                rule_votes[p.name].add(key)
    ranked = sorted((x.name for x in COMPOSITES), key=lambda x: (-len(term_votes[x]), x))
    programs = sorted((p.name for p in SPACE if p.term.op and rule_votes[p.name]),
                      key=lambda x: (-len(rule_votes[x]), INDEX[x]))
    return dict(development=digest(dev), trials=len(dev)*len(SPACE),
                terms=[n for n in ranked if len(term_votes[n]) >= 2][:3],
                programs=programs[:18], ranking=ranked,
                term_support={n: sorted(ids) for n, ids in term_votes.items()},
                program_support={n: sorted(ids) for n, ids in rule_votes.items() if ids})


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("development", type=Path)
    ap.add_argument("output", type=Path)
    args = ap.parse_args()
    library = discover(json.loads(args.development.read_text()))
    dump(args.output, library)
    print(library["terms"], digest(library))
