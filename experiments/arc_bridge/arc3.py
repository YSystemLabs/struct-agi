"""Prequential action-effect prediction from local ARC-AGI-3 JSONL recordings."""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path

from rewrite import Partition


@dataclass(frozen=True)
class Observation:
    frame: tuple
    level: int
    state: str
    available: tuple

    @classmethod
    def parse(cls, data):
        grid = tuple(map(tuple, data["frame"][-1]))
        if len(grid) != 64 or any(len(row) != 64 for row in grid):
            raise ValueError("expected a final 64x64 observation")
        return cls(grid, data["levels_completed"], data["state"],
                   tuple(data["available_actions"]))


def effect(before, after):
    """Translation-invariant proxy. Spatial layout is deliberately discarded."""
    changes = Counter((x, y) for a, b in zip(before.frame, after.frame)
                      for x, y in zip(a, b) if x != y)
    return after.level - before.level, after.state, tuple(sorted(changes.items()))


def contacts(frame):
    """For each color, count directed four-neighbor contacts with other colors."""
    counts = [Counter() for _ in range(16)]
    for r, row in enumerate(frame):
        for c, value in enumerate(row):
            if not 0 <= value < len(counts):
                raise ValueError("invalid color")
            if r and value != frame[r-1][c]:
                other = frame[r-1][c]
                counts[value]["up", other] += 1
                counts[other]["down", value] += 1
            if c and value != row[c-1]:
                other = row[c-1]
                counts[value]["left", other] += 1
                counts[other]["right", value] += 1
    return tuple(tuple(sorted(counter.items())) for counter in counts)


def token(action):
    value = action["id"]
    if isinstance(value, str):
        value = 0 if value == "RESET" else int(value.removeprefix("ACTION"))
    data = action.get("data") or {}
    if value not in range(8):
        raise ValueError("unknown action")
    if value == 6 and not all(k in data and type(data[k]) is int and 0 <= data[k] < 64
                              for k in ("x", "y")):
        raise ValueError("ACTION6 needs x and y in [0,63]")
    return value, json.dumps(data, sort_keys=True, separators=(",", ":"))


class Online:
    """All experts are retained. Only history-equivalent outputs are aliased."""

    names = ("global", "action", "level_action", "previous", "last") + tuple(
        f"contact_{i}" for i in range(16)
    )
    penalties = (0, 1, 2, 3, 1) + (3,) * 16

    def __init__(self, warmup=8):
        self.warmup = warmup
        self.counts = [defaultdict(Counter) for _ in self.names]
        self.loss = [0] * len(self.names)
        self.steps = 0
        self.cancel_context()
        self.groups = Partition.start(len(self.names))
        self.frozen = tuple(range(len(self.names)))

    def cancel_context(self):
        self.last = None

    def predict(self, obs, action, features):
        base = (obs.level, action)
        keys = ((), action, base, (base, self.last), None) + tuple(
            (base, signature) for signature in features
        )
        guesses = []
        for i, key in enumerate(keys):
            count = self.counts[i].get(key)
            if i == 4 and self.last is not None:
                guess = self.last
            elif count:
                guess = count.most_common(1)[0][0]
            elif not guesses:
                guess = (0, obs.state, ())
            else:
                guess = guesses[min(i - 1, 2)]
            guesses.append(guess)
        return keys, tuple(guesses)

    def best(self, indices):
        return min(indices, key=lambda i: (self.loss[i] + self.penalties[i], i))

    def ticket(self, obs, action):
        """Make the prediction before receiving the next observation."""
        features = contacts(obs.frame)
        keys, guesses = self.predict(obs, action, features)
        expanded = self.groups.observe(guesses)
        # Within a block every loss is identical. Keep its cheapest program for
        # this decision and retain the remaining programs for the next input.
        chosen = self.best(self.best(block) for block in expanded.blocks)
        locked = self.best(self.frozen)
        basic = self.best(range(5))
        guarded = self.best(set(self.frozen).union(range(5)))
        # Compare logged actions to probes on supported, parameter-free actions.
        # A suggestion is neither an executed intervention nor an oracle label.
        options = [(a, self.predict(obs, (a, "{}"), features)[1])
                   for a in sorted(obs.available) if a in (1, 2, 3, 4, 5, 7)]
        probe, _ = self.groups.best_probe(options)
        return keys, guesses, chosen, locked, probe, expanded, basic, guarded

    def learn(self, ticket, actual):
        keys, guesses, chosen, locked, probe, expanded, basic, guarded = ticket
        old = self.groups
        self.groups = expanded
        for i, (key, guess) in enumerate(zip(keys, guesses)):
            self.loss[i] += int(actual != guess)
            if i != 4:
                self.counts[i][key][actual] += 1
        self.last = actual
        self.steps += 1
        if self.steps == self.warmup:
            # Simulate irreversible deletion. Keep the lowest-penalty member
            # of each prediction-history class. Shadow copies never vote here.
            self.frozen = tuple(self.best(block) for block in self.groups.blocks)
        return {
            "steps": 1, "global": guesses[0] == actual, "action": guesses[1] == actual,
            "level_action": guesses[2] == actual, "last": guesses[4] == actual,
            "basic": guesses[basic] == actual, "guarded": guesses[guarded] == actual,
            "frozen": guesses[locked] == actual, "reversible": guesses[chosen] == actual,
            "splits": len(self.groups.blocks) - len(old.blocks),
            "probe_available": probe is not None,
            "divergent": guesses[chosen] != guesses[locked],
            "rescued": guesses[chosen] == actual != guesses[locked],
            "lost": guesses[locked] == actual != guesses[chosen],
        }


def replay(path, warmup=8):
    model, stats = Online(warmup), Counter()
    previous, game = None, None
    digest = sha256()
    for line in path.read_bytes().splitlines(keepends=True):
        digest.update(line)
        data = json.loads(line)["data"]
        if game is None:
            game = data["game_id"]
        if game != data["game_id"]:
            raise ValueError("use one game per recording")
        action = token(data["action_input"])
        if action[0] == 0:
            previous = Observation.parse(data)
            model.cancel_context()
            stats["resets"] += 1
            continue
        if previous is None or previous.state != "NOT_FINISHED":
            raise ValueError("missing RESET before action")
        if action[0] not in previous.available:
            raise ValueError("action not advertised by previous observation")
        ticket = model.ticket(previous, action)
        current = Observation.parse(data)
        stats.update(model.learn(ticket, effect(previous, current)))
        previous = current
    if not stats["steps"]:
        raise ValueError(f"no playable transitions in {path.name}")
    stats["remaining_frozen"] = len(model.frozen)
    stats["final_classes"] = len(model.groups.blocks)
    return dict(game=game, sha256=digest.hexdigest(), stats=dict(stats))


def run(paths, warmup=8):
    if warmup < 1 or not paths:
        raise ValueError("supply recordings and a positive warmup")
    results = sorted((replay(p, warmup) for p in paths), key=lambda r: r["sha256"])
    if len({r["sha256"] for r in results}) != len(results):
        raise ValueError("duplicate recording")
    totals = defaultdict(Counter)
    for r in results:
        for group in ("all", r["game"]):
            totals[group].update(r["stats"])
            totals[group]["files"] += 1
    return dict(warmup=warmup, experts=len(Online.names), totals=totals, files=results)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("traces", type=Path, nargs="+")
    parser.add_argument("--warmup", type=int, default=8)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = run(args.traces, args.warmup)
    print(json.dumps(report["totals"], indent=2))
    args.output.write_text(json.dumps(report, sort_keys=True, indent=2) + "\n")
