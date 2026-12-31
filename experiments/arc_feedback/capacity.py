"""F6c. Exhaustive output-set test, restricted to F4's click-click pairs."""
from argparse import ArgumentParser
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from common import check_code, unseal, seal, digest, image_hash, put, read
from fork import prepare, create, input_key, contrast, guarded
from factors import GROUPS, View, rewrite


def possible(model, q, action):
    tight = {image_hash(q.x): q.x}
    others = {}
    for old in model.past[6]:
        z = rewrite(model, q, action, old, 'full')[0]
        tight[image_hash(z)] = z
        for x in (rewrite(model, q, action, old, 'single')[0],
                  guarded(model, q, action, old, 'near')[0], model.patch(q, action, old, 'button')[0]):
            others[image_hash(x)] = x
    return tight, {**tight, **others}


def values(left, right):
    return sorted({contrast(x, y) for x in left.values() for y in right.values()})


def eligible(row):
    return row['a'][0] == row['b'][0] == 6


def compute(args, name):
    check_code('f6c')
    group = 'earlier' if name in GROUPS['earlier'] else 'extra'
    prior = unseal(args.base/('f4-'+group)/(name+'.pred.json'))
    slots = [(j, d) for j, d in enumerate(prior['steps']) if eligible(d)]
    if not slots:
        return
    model, path = prepare(args, name, 'rnd')
    if digest(path) != digest(prior['history']['rnd']):
        raise ValueError('changed history')
    env = create(args, name)
    prefix = []
    forecasts = {}
    for j, row in slots:
        new = row['prefix']
        if prefix != new[:len(prefix)]:
            raise ValueError('changed trajectory')
        for a in new[len(prefix):]:
            env.step(a)
        prefix = new
        if input_key(env.obs) != row['state']:
            raise ValueError('changed input')
        left, right = [possible(model, View(env.obs), row[k]) for k in ('a', 'b')]
        tight = values(left[0], right[0])
        extended = values(left[1], right[1])
        forecasts[str(j)] = dict(tight=tight, expanded=extended)
    seal(args.out/(name+'.pred.json'), forecasts)


def summary(base, out):
    totals = {}
    for group, names in GROUPS.items():
        panel = base/('f4-'+group)
        by_game = {}
        for name in names:
            old = unseal(panel/(name+'.pred.json'))
            slots = [j for j, s in enumerate(old['steps']) if eligible(s)]
            if not slots:
                continue
            archive = unseal(out/(name+'.pred.json'))
            if set(archive) != set(map(str, slots)):
                raise ValueError('clicks missing')
            y = read(panel/(name+'.truth.json'))
            hits = []
            for j in slots:
                t = archive[str(j)]
                h = old['steps'][j]['forecasts']['rnd']['relative']['delta']
                if not {h} <= set(t['tight']) <= set(t['expanded']):
                    raise ValueError('not a superset')
                if y[j]['diff']:
                    goal = y[j]['delta']
                    hits.append(dict(j=j, model=int(h == goal), tight=int(goal in t['tight']),
                                     expanded=int(goal in t['expanded'])))
            if hits:
                by_game[name] = hits
        entries = [e for v in by_game.values() for e in v]
        counts = {k: sum(x[k] for x in entries) for k in ('model', 'tight', 'expanded')}
        totals[group] = dict(games=by_game, n=len(by_game), pairs=len(entries), counts=counts)
    return totals


if __name__ == '__main__':
    p = ArgumentParser()
    for key in ('engine', 'assets', 'extra', 'base', 'out'):
        p.add_argument(key, type=Path)
    p.add_argument('--jobs', type=int, default=4)
    args = p.parse_args()
    check_code('f6c')
    args.out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(partial(compute, args), GROUPS['extra']+GROUPS['earlier']))
    result = summary(args.base, args.out)
    put(args.out/'scores.json', result)
    for group, r in result.items():
        print(group, r['n'], r['pairs'], r['counts'])
