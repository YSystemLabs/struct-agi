"""Bounded interactive test on the ARC-AGI toolkit BT11 fixture, entirely offline."""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from itertools import product
from pathlib import Path
from statistics import mean


@dataclass(frozen=True)
class Feedback:
    level: int
    state: str
    legal: tuple[int, ...]


def period(trace):
    """Shortest periodic continuation consistent with a successful prefix."""
    for n in range(1, len(trace) + 1):
        if all(x == trace[i % n] for i, x in enumerate(trace)):
            return tuple(trace[:n])
    raise ValueError("empty successful prefix")


def proposals(legal, memory, blocked, width=3):
    if memory and set(memory) <= set(legal) and memory not in blocked:
        yield memory
    for n in range(1, width + 1):
        for word in product(legal, repeat=n):
            # A finite match is not enough. (1,2,1) and (1,2) diverge at step 4.
            n0 = len(period(word))
            duplicate = n0 < n and n % n0 == 0
            if word != memory and word not in blocked and not duplicate:
                yield word


def play(step, order, reuse=True, budget=192):
    """step(0) resets. No access to game objects, source or winning actions."""
    if budget < 1:
        raise ValueError("positive budget required")
    obs = step(0)
    calls, failed, revocations, promoted, saved = 1, 0, 0, 0, 0
    memory, blocked = (), set()
    while obs.state == "NOT_FINISHED" and calls < budget:
        if obs.level >= len(order):
            raise ValueError("supply an order for each level")
        legal = sorted((x for x in obs.legal if x in (1, 2, 3, 4, 5, 7)),
                       reverse=order[obs.level])
        word = next(proposals(legal, memory, blocked), None)
        if not word:
            break
        start = obs.level
        trace = []
        while calls < budget:
            action = word[len(trace) % len(word)]
            if action not in obs.legal:
                raise ValueError("a level changed its action set during a macro")
            trace.append(action)
            obs = step(action)
            calls += 1
            if obs.state != "NOT_FINISHED" or obs.level != start:
                break
        if obs.state == "GAME_OVER":
            failed += 1
            blocked.add(word)
            if word == memory:
                revocations += 1
                memory = ()
            if calls >= budget:
                break
            obs = step(0)
            calls += 1
            if obs.level != start:
                blocked.clear()
                memory = ()
        elif obs.level > start or obs.state == "WIN":
            blocked.clear()
            if reuse:
                memory = period(trace)
                promoted += 1
                saved += len(trace) - len(memory)
        else:
            break
    return dict(won=obs.state == "WIN", levels=obs.level, calls=calls, failures=failed,
                revocations=revocations, promoted=promoted, actions_elided=saved)


def fixture():
    # Official sources must be supplied separately on PYTHONPATH.
    from arcengine import ActionInput, GameAction
    from test_environment_files.game1.bt11 import Bt11
    env = Bt11()

    def step(action):
        data = env.perform_action(ActionInput(id=GameAction.from_id(action)), raw=True)
        return Feedback(data.levels_completed, data.state.name, tuple(data.available_actions))
    return step


def sweep():
    # Exhaust all per-level forward/backward tie orders. Both policies get
    # identical orders and fresh instances. These are not independent games.
    rows = []
    for order in product((False, True), repeat=5):
        rows.append(dict(reverse=order, local=play(fixture(), order, False),
                         transfer=play(fixture(), order, True)))
    summary = {}
    for arm in ("local", "transfer"):
        runs = [row[arm] for row in rows]
        calls = [run["calls"] for run in runs]
        summary[arm] = dict(wins=sum(run["won"] for run in runs), runs=len(runs),
                            mean_calls=mean(calls), min_calls=min(calls),
                            max_calls=max(calls), mean_failures=mean(r["failures"] for r in runs))
    return dict(summary=summary, rows=rows)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    result = sweep()
    print(json.dumps(result["summary"], indent=2))
    args.output.write_text(json.dumps(result, indent=2, sort_keys=True) + "\n")
