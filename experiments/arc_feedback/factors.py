"""F6. Separate relative-coordinate priors, repeat counts and source guards."""
from argparse import ArgumentParser
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from random import Random
from statistics import mean
import numpy as np

from common import check_code, seed, seal, unseal, put, read, signs
from fork import create, guarded, PLAY, AUX
from trajectory import choose, choices, capture, slate
from world import View, Learner, template

GROUPS = dict(earlier=PLAY, extra=AUX)
VARIANTS = ('origin', 'single', 'flat', 'full', 'recent', 'distance', 'loose', 'free')


def pick(key, votes, example, kind):
    if kind == 'single':
        votes = Counter(example.items())
    elif kind == 'flat':
        votes = dict.fromkeys(votes, 1)
    elif kind == 'recent':
        votes = {(k, f): 2*v+int(example.get(k) == f) for (k, f), v in votes.items()}
    elif kind == 'distance':
        def score(pair):
            (k, f), count = pair
            return -count, np.abs(np.frombuffer(f, dtype=np.int8).astype(int)).mean(), k
        return min(votes.items(), key=score)[0]
    return template(len(votes), key, votes)


def rewrite(model, q, a, record, kind):
    z = q.x.copy()
    refs = q.origins(a)
    for key in record.edits:
        code, n = key
        src, dst = divmod(code, 16)
        k, form = pick(key, model.counts[a[0], code, n], record.shapes[key], kind)
        if k not in refs:
            continue
        pos = np.frombuffer(form, dtype=np.int8).reshape(-1, 2).astype(np.int16) + refs[k]
        if pos.min() < 0 or pos.max() >= 64:
            continue
        i, j = pos.T
        good = q.x[i, j] == src
        if kind == 'free' or good.all():
            z[i, j] = dst
        elif kind == 'loose':
            z[i[good], j[good]] = dst
    return z, q.level+record.event[0], record.event[1]


def predict(model, q, a):
    costs = model.proximity(q, a)
    if not costs:
        return dict.fromkeys(VARIANTS, capture((q.x, q.level, q.status)))
    nearest = model.past[a[0]][int(np.argmin(costs))]
    pred = {k: rewrite(model, q, a, nearest, k) for k in VARIANTS if k != 'origin'}
    pred['origin'] = guarded(model, q, a, nearest, 'origin')
    check = model.candidates(q, a, costs)['relative']
    if not np.array_equal(check[0], pred['full'][0]) or check[1:] != pred['full'][1:]:
        raise ValueError('full differs from original model')
    return {k: capture(v) for k, v in pred.items()}


def game(args, name):
    check_code('f6')
    model = Learner()
    history, tests, truth = [], [], []
    seen = set()
    for run in range(3):
        rng = Random(seed('factors', name, run))
        env = create(args, name)
        for j in range(24):
            reset = j == 0 or env.obs[3] != 'NOT_FINISHED' or not env.obs[1]
            if reset and j:
                env = create(args, name)
            q = View(env.obs)
            offered = choices(env.obs, Random(seed('factors-options', name, run, j)))
            a = choose('rnd', offered, None, q, rng, j)
            row = dict(key=slate(q, a), image=q.id, action=a, reset=reset)
            if run == 0:
                options = model.candidates(q, a)
                y = env.step(a)
                model.update(q, a, y, options)
                seen.add(q.id)
                history.append(dict(**row, after=capture((y[0], *y[2:]))))
            else:
                tests.append(dict(**row, novel=q.id not in seen, guesses=predict(model, q, a)))
                y = env.step(a)
                truth.append(dict(after=capture((y[0], *y[2:])), changed=not np.array_equal(q.x, y[0])))
    seal(args.out/(name+'.pred.json'), dict(history=history, tests=tests))
    put(args.out/(name+'.truth.json'), truth)
    print(name, len(tests), flush=True)


def grade(out, name):
    data = unseal(out/(name+'.pred.json'))
    truth = read(out/(name+'.truth.json'))
    if len(data['history']) != 24 or len(data['tests']) != 48:
        raise ValueError('incorrect budget')
    seen = {r['image'] for r in data['history']}
    if any(r['novel'] != (r['image'] not in seen) for r in data['tests']):
        raise ValueError('novelty mismatch')
    rows = list(zip(data['tests'], truth, strict=True))
    result = {}
    for label in ('all', 'new', 'change', 'new_change'):
        subset = [(q, y) for q, y in rows if ('new' not in label or q['novel'])
                  and ('change' not in label or y['changed'])]
        if subset:
            rates = {k: mean(float(q['guesses'][k] == y['after']) for q, y in subset) for k in VARIANTS}
            result[label] = dict(n=len(subset), rates=rates)
    return result


def summary(root):
    data = {}
    for group, names in GROUPS.items():
        games = {n: grade(root, n) for n in names}
        totals = {}
        for m in ('all', 'new', 'change', 'new_change'):
            items = [r[m] for r in games.values() if m in r]
            if not items:
                continue
            rates = {k: mean(t['rates'][k] for t in items) for k in VARIANTS}
            paired = {k: signs([t['rates']['full']-t['rates'][k] for t in items]) for k in VARIANTS}
            totals[m] = dict(n=len(items), steps=sum(t['n'] for t in items), rates=rates, paired=paired)
        data[group] = dict(games=games, summary=totals)
    return data


if __name__ == '__main__':
    p = ArgumentParser()
    for key in ('engine', 'assets', 'extra', 'out'):
        p.add_argument(key, type=Path)
    p.add_argument('--jobs', type=int, default=4)
    args = p.parse_args()
    check_code('f6')
    args.out.mkdir(parents=True, exist_ok=True)
    todo = sorted(AUX+PLAY, key=lambda x: (x != 'sheep_herder', x))
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(partial(game, args), todo))
    s = summary(args.out)
    put(args.out/'scores.json', s)
    for g, v in s.items():
        print(g, v['summary']['all']['rates'])
