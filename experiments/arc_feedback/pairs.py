"""F7. Fresh paired clicks, nested training size, alignment and shuffle controls."""
from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from functools import partial
from pathlib import Path
from random import Random
from statistics import mean

import numpy as np

from common import check_code, digest, put, read, seal, seed, signs, unseal
from factors import rewrite
from fork import create, family, fork_answer, ticket
from local import Field
from scenes import input_key
from trajectory import choose, choices, capture, slate
from value import GROUPS
from world import View, Learner

MODES = ('full', 'single', 'shift', 'local', 'shuffled', 'mix', 'blank')


def fit(args, name, previous):
    model = Learner()
    history, clicks, versions = [], [], {}
    for run in range(3):
        env = create(args, name)
        rng = Random(seed('fork-train', name, 'rnd') if not run else seed('local-train', name, run))
        for j in range(24):
            if env.obs[3] != 'NOT_FINISHED' or not env.obs[1]:
                env = create(args, name)
            q = View(env.obs)
            key = seed('fork-menu', name, j) if not run else seed('local-menu', name, run, j)
            action = choose('rnd', choices(env.obs, Random(key)), model, q, rng, j)
            options = model.candidates(q, action)
            y = env.step(action)
            if action[0] == 6:
                clicks.append((q.x, action, y[0]))
            history.append(dict(action=action, key=slate(q, action), before=q.id,
                                after=capture((y[0], y[2], y[3]))))
            model.update(q, action, y, options)
        if run == 0 and digest(history) != digest(previous['history']['rnd']):
            raise ValueError('first training block does not match F4')
        if run in (0, 2):
            versions[str(len(history))] = (deepcopy(model), Field(clicks), Field(clicks, permute=True))
    return versions, history


def infer(version, q, a):
    model, field, shuffle = version
    blank = q.x, q.level, q.status
    costs = model.proximity(q, a)
    if not costs:
        return dict.fromkeys(MODES, blank)
    old = model.past[6][int(np.argmin(costs))]
    full = model.candidates(q, a, costs)['relative']
    return dict(full=full, blank=blank, single=rewrite(model, q, a, old, 'single'),
                shift=model.patch(q, a, old, 'button'),
                local=(field.apply(q.x, a), *full[1:]),
                shuffled=(shuffle.apply(q.x, a), *full[1:]),
                mix=(field.apply(q.x, a, base=full[0]), *full[1:]))


def generate(versions, images, obs, path, a, b):
    q = View(obs)
    plans = {}
    for budget, version in versions.items():
        left, right = [infer(version, q, action) for action in (a, b)]
        plans[budget] = {k: ticket(left[k], right[k]) for k in MODES}
    return dict(state=input_key(obs), before=q.id, new=q.id not in images, prefix=list(path),
                a=a, b=b, plans=plans)


def predict_old(args, name, previous, versions, images):
    records = []
    env = create(args, name)
    path = []
    for i, t in enumerate(previous['steps']):
        if not t['a'][0] == t['b'][0] == 6:
            continue
        if t['prefix'][:len(path)] != path:
            raise ValueError('different episode')
        for move in t['prefix'][len(path):]:
            env.step(move)
        path = t['prefix']
        slot = generate(versions, images, env.obs, path, t['a'], t['b'])
        if slot['state'] != t['state'] or slot['plans']['24']['full'] != t['forecasts']['rnd']['relative']:
            raise ValueError('F4 differs')
        slot['index'] = i
        records.append(slot)
    return records


def predict_new(args, name, versions, images):
    records, seen_a = [], []
    for run in range(2):
        env = create(args, name)
        rng = Random(seed('local-eval', name, run))
        path = []
        for j in range(24):
            if env.obs[3] != 'NOT_FINISHED' or not env.obs[1]:
                break
            q = View(env.obs)
            options = choices(env.obs, Random(seed('local-test-menu', name, run, j)))
            paired = j % 3 == 0 and 6 in q.actions
            if paired:
                a, b = rng.sample([v for v in options if v[0] == 6], 2)
                records.append(generate(versions, images, env.obs, path, a, b))
            else:
                a = choose('rnd', options, None, q, rng, j)
            y = env.step(a)
            if paired:
                seen_a.append(capture((y[0], y[2], y[3])))
            path.append(a)
    return records, seen_a


def game(args, name):
    check_code('f7')
    group = 'earlier' if name in GROUPS['earlier'] else 'extra'
    previous = unseal(args.base/('f4-'+group)/(name+'.pred.json'))
    versions, history = fit(args, name, previous)
    images = {r['before'] for r in history}
    old = predict_old(args, name, previous, versions, images)
    fresh, seen_a = predict_new(args, name, versions, images)
    seal(args.out/(name+'.pred.json'), dict(history=history, old=old, fresh=fresh))
    gold = [fork_answer(args, name, r) for r in fresh]
    if [r['frames'][0] for r in gold] != seen_a:
        raise ValueError('branch A replay mismatch')
    put(args.out/(name+'.truth.json'), gold)
    print(name, len(fresh), flush=True)


def grade(records, truth):
    data = list(zip(records, truth, strict=True))
    evaluations = {}
    for m in ('all', 'different', 'same', 'new_diff'):
        sub = [(r, y) for r, y in data if m == 'all' or
               (m == 'same' and not y['diff']) or (m == 'different' and y['diff'])
               or (m == 'new_diff' and r['new'] and y['diff'])]
        if not sub:
            continue
        scores = {}
        for b in ('24', '72'):
            for k in (*MODES, 'either'):
                alternatives = ('local', 'full') if k == 'either' else (k,)
                contrasts, joint = [], []
                for r, y in sub:
                    p = [r['plans'][b][v] for v in alternatives]
                    contrasts.append(float(any(s['delta'] == y['delta'] for s in p)))
                    for j in (0, 1):
                        joint.append(float(any(s['frames'][j] == y['frames'][j] for s in p)))
                scores[b+'/'+k] = dict(delta=mean(contrasts), count=int(sum(contrasts)), frame=mean(joint))
        evaluations[m] = dict(n=len(sub), scores=scores)
    return evaluations


def aggregate(games):
    results = {}
    for mode in ('all', 'different', 'same', 'new_diff'):
        unit = {n: g[mode] for n, g in games.items() if mode in g}
        if not unit:
            continue
        rates = {}
        for arm in next(iter(unit.values()))['scores']:
            groups = defaultdict(list)
            for n, g in unit.items():
                groups[family(n)].append(g['scores'][arm]['delta'])
            rates[arm] = dict(delta=mean(g['scores'][arm]['delta'] for g in unit.values()),
                              family=mean(mean(v) for v in groups.values()),
                              count=sum(g['scores'][arm]['count'] for g in unit.values()),
                              frame=mean(g['scores'][arm]['frame'] for g in unit.values()))

        def paired(a, b):
            return signs([g['scores'][a]['delta'] - g['scores'][b]['delta'] for g in unit.values()])

        results[mode] = dict(games=len(unit), groups=len({family(n) for n in unit}),
                             pairs=sum(g['n'] for g in unit.values()), rates=rates,
                             vs_full=paired('24/local', '24/full'), vs_shuffle=paired('24/local', '24/shuffled'),
                             more_local=paired('72/local', '24/local'), more_full=paired('72/full', '24/full'))
    return results


def summary(base, out):
    result = {}
    for group, names in GROUPS.items():
        source = base/('f4-'+group)
        reports = dict(fresh={}, old={})
        for name in names:
            r = unseal(out/(name+'.pred.json'))
            p = unseal(source/(name+'.pred.json'))
            if len(r['history']) != 72 or r['history'][:24] != p['history']['rnd']:
                raise ValueError('not nested training')
            used = {t['before'] for t in r['history']}
            for entry in r['fresh']+r['old']:
                if entry['new'] != (entry['before'] not in used) or entry['a'] == entry['b']:
                    raise ValueError('invalid pair')
            prev = read(source/(name+'.truth.json'))
            reports['fresh'][name] = grade(r['fresh'], read(out/(name+'.truth.json')))
            reports['old'][name] = grade(r['old'], [prev[t['index']] for t in r['old']])
        result[group] = {k: dict(games=v, summary=aggregate(v)) for k, v in reports.items()}
    return result


if __name__ == '__main__':
    p = ArgumentParser()
    for key in ('engine', 'assets', 'extra', 'base', 'out'):
        p.add_argument(key, type=Path)
    p.add_argument('--jobs', type=int, default=4)
    args = p.parse_args()
    check_code('f7')
    args.out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(partial(game, args), GROUPS['extra']+GROUPS['earlier']))
    result = summary(args.base, args.out)
    put(args.out/'scores.json', result)
    for group, r in result.items():
        t = r['fresh']['summary']['different']
        print(group, t['games'], t['pairs'], t['vs_full'])
