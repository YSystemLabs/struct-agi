"""F6b. Replay F4's fixed inputs with single and pooled anchors. Reuse archived truth."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from statistics import mean
import numpy as np

from common import check_code, seal, unseal, read, put, signs, digest
from scenes import input_key
from fork import prepare, create, guarded, ticket
from factors import GROUPS, VARIANTS, rewrite
from world import View


def alternatives(model, q, action):
    costs = model.proximity(q, action)
    if not costs:
        return dict.fromkeys(VARIANTS, (q.x, q.level, q.status))
    record = model.past[action[0]][int(np.argmin(costs))]
    answers = {k: rewrite(model, q, action, record, k) for k in VARIANTS if k != 'origin'}
    answers['origin'] = guarded(model, q, action, record, 'origin')
    return answers


def replay(args, name):
    check_code('f6b')
    tag = 'earlier' if name in GROUPS['earlier'] else 'extra'
    old = unseal(args.base/('f4-'+tag)/(name+'.pred.json'))
    model, history = prepare(args, name, 'rnd')
    if digest(history) != digest(old['history']['rnd']):
        raise ValueError('history changed '+name)
    env = create(args, name)
    output = []
    prefix = []
    for slot in old['steps']:
        new = slot['prefix']
        if prefix != new[:len(prefix)]:
            raise ValueError('not one trajectory')
        for a in new[len(prefix):]:
            env.step(a)
        prefix = new
        if input_key(env.obs) != slot['state']:
            raise ValueError('changed input')
        q = View(env.obs)
        left, right = [alternatives(model, q, slot[t]) for t in ('a', 'b')]
        guesses = {k: ticket(left[k], right[k]) for k in VARIANTS}
        for k, source in [('full', 'relative'), ('origin', 'origin')]:
            if guesses[k] != slot['forecasts']['rnd'][source]:
                raise ValueError('changed predictions '+name)
        output.append(guesses)
    seal(args.out/(name+'.pred.json'), output)
    print(name, len(output), flush=True)


def grade(base, out, name):
    archive = unseal(base/(name+'.pred.json'))
    answers = read(base/(name+'.truth.json'))
    predictions = unseal(out/(name+'.pred.json'))
    rows = list(zip(archive['steps'], answers, predictions, strict=True))
    for slot, truth, guesses in rows:
        if any(guesses[k] != slot['forecasts']['rnd'][source] for k, source in
               [('full', 'relative'), ('origin', 'origin')]):
            raise ValueError('F4 prediction does not match')
        for v in guesses.values():
            if v['frames'] == truth['frames'] and v['delta'] != truth['delta']:
                raise ValueError('an exact pair must imply an exact contrast')

    def take(mode, s, y):
        if mode == 'all':
            return True
        if mode == 'same':
            return not y['diff']
        if not y['diff']:
            return False
        if mode == 'clicks':
            return s['a'][0] == s['b'][0] == 6
        return mode == 'different' or s['new_screen']

    data = {}
    for mode in ('all', 'same', 'different', 'new_diff', 'clicks'):
        sub = [(y, p) for s, y, p in rows if take(mode, s, y)]
        if not sub:
            continue
        scores = {}
        for k in VARIANTS:
            scores[k] = dict(frame=mean(float(y['frames'][i] == p[k]['frames'][i]) for y, p in sub for i in (0, 1)),
                             both=mean(float(y['frames'] == p[k]['frames']) for y, p in sub),
                             delta=mean(float(y['delta'] == p[k]['delta']) for y, p in sub))
        data[mode] = dict(n=len(sub), scores=scores)
    return data


def summary(base, out):
    result = {}
    for group, names in GROUPS.items():
        games = {n: grade(base/('f4-'+group), out, n) for n in names}
        totals = {}
        for mode in ('all', 'same', 'different', 'new_diff', 'clicks'):
            rows = [v[mode] for v in games.values() if mode in v]
            if not rows:
                continue
            rates, paired = {}, {}
            for field in ('frame', 'both', 'delta'):
                rates[field] = {k: mean(r['scores'][k][field] for r in rows) for k in VARIANTS}
                paired[field] = {k: signs([r['scores']['full'][field]-r['scores'][k][field] for r in rows])
                                 for k in VARIANTS}
            totals[mode] = dict(n=len(rows), pairs=sum(r['n'] for r in rows), rates=rates, paired=paired)
        result[group] = dict(games=games, summary=totals)
    return result


if __name__ == '__main__':
    p = ArgumentParser()
    for key in ('engine', 'assets', 'extra', 'base', 'out'):
        p.add_argument(key, type=Path)
    p.add_argument('--jobs', type=int, default=4)
    args = p.parse_args()
    check_code('f6b')
    args.out.mkdir(parents=True, exist_ok=True)
    todo = sorted(GROUPS['extra']+GROUPS['earlier'], key=lambda x: (x != 'sheep_herder', x))
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(partial(replay, args), todo))
    put(args.out/'scores.json', summary(args.base, args.out))
