"""F5. Measure the marginal value of every choice among 24 possible fifth clicks."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from random import Random
from statistics import mean

import numpy as np
from common import check_code, put, read, seal, seed, signs, unseal
from explain import Belief
from fork import create
from scenes import TAP, clicks, input_key, response

EXTRA_TAP = tuple('ball_sifting gp01 mm01 mm02 mm03 mm04 mm05 ms02 one_step_tetris qr01 qr04 sf04 tb01'.split())
POLICIES = ('active', 'blind', 'visual', 'spread', 'disagree', 'cover', 'mass')
GROUPS = dict(earlier=TAP, extra=EXTRA_TAP)


def choose(image, pool, history):
    """No holdout positions and no candidate responses are inputs."""
    bank = Belief(image, pool)
    ids = list(range(len(history)))
    left = list(range(len(history), len(pool)))
    choices = {p: bank.select(ids, history, p) for p in POLICIES}
    weights, probs, _, _ = bank.estimate(ids, history, left)
    sim = (bank.k[:, left][:, :, left] * weights[:, None, None]).sum(axis=0)
    coverage = sim.sum(axis=1)
    ambiguity = 1 - probs.max(axis=1)
    choices['product'] = left[max(range(len(left)), key=lambda i: (ambiguity[i]*coverage[i], coverage[i]))]
    return choices


def game(args, name):
    check_code('f5')
    start = create(args, name).obs
    if 6 not in start[1]:
        raise ValueError(name + ' has no pointer')
    state = input_key(start)
    points = clicks(start[0], Random(seed('marginal-v1', name)), 92)
    pool, test = points[:28], points[28:]
    if len(set(points)) != len(points):
        raise ValueError('duplicate action')

    def query(action):
        env = create(args, name)
        if input_key(env.obs) != state:
            raise ValueError('changed reset ' + name)
        return response(env.step(action))

    initial = [query(a) for a in pool[:4]]
    selected = choose(start[0], pool, initial)
    seal(args.out/(name+'.selection.json'), dict(pool=pool, state=state, history=initial, selected=selected))
    bank = Belief(start[0], points)
    target = list(range(28, 92))
    base = bank.predict(list(range(4)), initial, target, True)
    variants = []
    for j in range(4, 28):
        label = query(pool[j])
        guess = bank.predict([0, 1, 2, 3, j], initial+[label], target, True)
        variants.append(dict(index=j, answer=label, forecast=guess))
    seal(args.out/(name+'.pred.json'), dict(base=base, test=test, variants=variants))
    gold = [query(a) for a in test]
    if query(test[0]) != gold[0] or query(pool[0]) != initial[0]:
        raise ValueError('replay mismatch '+name)
    put(args.out/(name+'.truth.json'), gold)
    print(name, len(set(gold)), flush=True)


def grade(root, name):
    entry = unseal(root/(name+'.selection.json'))
    record = unseal(root/(name+'.pred.json'))
    gold = read(root/(name+'.truth.json'))
    if len(set(map(tuple, entry['pool']+record['test']))) != 92 or len(gold) != 64:
        raise ValueError('invalid split')

    def count(predicted, labels):
        if not set(predicted) <= set(labels):
            raise ValueError('access to other labels')
        return sum(x == y for x, y in zip(predicted, gold, strict=True))

    before = count(record['base'], entry['history'])
    outcomes = {r['index']: count(r['forecast'], entry['history']+[r['answer']]) for r in record['variants']}
    if set(outcomes) != set(range(4, 28)):
        raise ValueError('missing variant')
    scores = list(outcomes.values())
    row = {k: outcomes[j] for k, j in entry['selected'].items()}
    row.update(before=before, random=mean(scores), best=max(scores), worst=min(scores))
    return dict(rates={k: v/64 for k, v in row.items()}, counts=scores, variable=min(scores) != max(scores),
                helped=sum(v > before for v in scores), hurt=sum(v < before for v in scores),
                flat=sum(v == before for v in scores))


def summary(root):
    data = {}
    for group, names in GROUPS.items():
        games = {n: grade(root, n) for n in names}
        order = next(iter(games.values()))['rates']
        results = {k: mean(g['rates'][k] for g in games.values()) for k in order}
        diffs = {k: signs([g['rates'][k]-g['rates']['random'] for g in games.values()]) for k in order}
        counts = {k: sum(g[k] for g in games.values()) for k in ('variable', 'helped', 'hurt', 'flat')}
        data[group] = dict(games=games, rates=results, counts=counts, vs_random=diffs)
    return data


if __name__ == '__main__':
    parser = ArgumentParser()
    for field in ('engine', 'assets', 'extra', 'out'):
        parser.add_argument(field, type=Path)
    parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args()
    check_code('f5')
    args.out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.jobs) as p:
        list(p.map(partial(game, args), EXTRA_TAP+TAP))
    data = summary(args.out)
    put(args.out/'scores.json', data)
    for group, r in data.items():
        print(group, r['counts'], r['rates'])
