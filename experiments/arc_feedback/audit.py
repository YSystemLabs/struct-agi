"""Offline audit. Read evidence, check provenance and recompute reported metrics."""
from collections import defaultdict
from hashlib import sha256
from statistics import mean
from common import HERE, check_code, digest, put, read, signs, unseal
from scenes import TAP, PLAY
import clicks
import trajectory
import fork
import value
import factors
import crossover
import capacity
import pairs


def ensure(condition, label):
    if not condition:
        raise ValueError(label)


def file_index(root):
    return {p.relative_to(root).as_posix(): sha256(p.read_bytes()).hexdigest()
            for p in sorted(root.rglob('*')) if p.is_file()}


def grid_targets(partitions, evidence):
    inventory = read(evidence/'inventory.json')
    for tag, info in inventory.items():
        targets = read(partitions/(tag+'.gold.json'))
        ensure(digest(targets) == info['y'], 'split changed')
        put(evidence/(tag+'.targets.json'), {k: digest(v) for k, v in targets.items()})


def rescore_grid(root, tag, info):
    """Independent score calculation from hashes. No test pixels needed."""
    predictions = unseal(root/(tag+'.json'))
    targets = read(root/(tag+'.targets.json'))
    ensure(targets.keys() == predictions.keys() == info['groups'].keys(), 'key mismatch')
    ensure(len(targets) == info['n'], 'task count mismatch')
    results = {}
    for size in ('one', 'two'):
        rows = {}
        groups = defaultdict(list)
        for name, r in predictions.items():
            if size not in r:
                continue
            t = r[size]
            answer = targets[name]
            correct = [float(x == answer) for x in t['pred']]
            row = {policy: correct[index] for policy, index in t['choices'].items()}
            row.update(all=float(r['all'] == answer), random=mean(correct), oracle=max(correct))
            if size == 'two':
                row['initial'] = float(r['one']['pred'][0] == answer)
                row['retain'] = row['initial'] if t['valid'][t['choices']['contrast']] else row['contrast']
            groups[info['groups'][name]].append(row)
            rows[name] = row
        if not rows:
            continue

        def average(seq):
            return {k: mean(v[k] for v in seq) for k in seq[0]}

        paired = {k: signs([r['contrast']-r[k] for r in rows.values()]) for k in ('first', 'largest', 'random')}
        results[size] = dict(n=len(rows), groups=len(groups), rates=average(list(rows.values())),
                             equal_family=average([average(v) for v in groups.values()]), paired=paired, rows=rows)
    ensure(read(root/(tag+'-scores.json')) == results, tag+' metrics changed')


def details(root):
    """Exploratory splits for the report. Never used by a model."""
    f1 = read(root/'f1/scores.json')['units']
    units = [r for d in f1.values() for r in d.values()]
    result = dict(states=len(units), constant=sum(r['distinct'] == 1 for r in units),
                  tests=sum(r['n'] for r in units),
                  unique_probes=sum(t['n'] for n in TAP for t in unseal(root/'f1'/(n+'.pred.json')).values()),
                  logical_probes=sum(t['logical'] for n in TAP for t in unseal(root/'f1'/(n+'.pred.json')).values()))
    for key in ('identity', 'mode'):
        result[key] = mean(mean(r[key] for r in rows.values()) for rows in f1.values())
    out = dict(f1=result)
    for group, names in factors.GROUPS.items():
        split = {}
        for name in names:
            pred = unseal(root/'f6'/(name+'.pred.json'))
            truth = read(root/'f6'/(name+'.truth.json'))
            for kind in ('click', 'key'):
                steps = [(r, y['after']) for r, y in zip(pred['tests'], truth, strict=True)
                         if (r['action'][0] == 6) == (kind == 'click')]
                if steps:
                    acc = {k: mean(float(t['guesses'][k] == y) for t, y in steps) for k in factors.VARIANTS}
                    split.setdefault(kind, []).append((len(steps), acc))
        out[group] = {g: dict(steps=sum(n for n, _ in rows), n=len(rows),
                             rates={k: mean(x[k] for _, x in rows) for k in factors.VARIANTS})
                      for g, rows in split.items()}
    return out


def extensions(root):
    """Validate disjoint click pairs and distinguish representational gains from selection."""
    report = {}
    for group, names in pairs.GROUPS.items():
        data = read(root/'f6c/scores.json')[group]['games']
        added, overlaps, misses = [], [], []
        count = 0
        for name in names:
            d = unseal(root/'f7'/(name+'.pred.json'))
            old = read(root/('f4-'+group)/(name+'.truth.json'))
            gold = read(root/'f7'/(name+'.truth.json'))

            def key(t):
                return t['state'], frozenset((tuple(t['a']), tuple(t['b'])))

            prior = {key(t) for t in d['old']}
            current = {key(t) for t in d['fresh']}
            ensure(not prior & current and len(current) == len(d['fresh']), 'repeated click pair')
            count += len(current)
            saved = {t['index']: t for t in d['old']}
            for hit in data.get(name, []):
                j = hit['j']
                if not hit['expanded'] and saved[j]['plans']['24']['local']['delta'] == old[j]['delta']:
                    added.append([name, j])
            for j, (t, y) in enumerate(zip(d['fresh'], gold, strict=True)):
                plan = t['plans']['72']
                if y['diff'] and plan['local']['delta'] == plan['full']['delta'] == y['delta']:
                    overlaps.append([name, j])
                if not y['diff'] and plan['local']['delta'] != y['delta']:
                    misses.append([name, j])
        report[group] = dict(recovered=added, both72=overlaps, false_positive72=misses, distinct=count)
    return report


def verify(root):
    for stage in ('setup', 'grid-plan', 'f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f6b', 'f6c', 'f7'):
        check_code(stage)
    expected = read(HERE/'reference.json')
    files = file_index(root)
    if expected['files'] != files:
        mismatches = [f for f in sorted(set(files) | set(expected['files']))
                      if files.get(f) != expected['files'].get(f)]
        raise ValueError('archive mismatch '+str(mismatches[:8]))
    for n in TAP:
        for t in unseal(root/'f1'/(n+'.pred.json')).values():
            ensure(len(set(map(tuple, t['pool']+t['test']))) == 128, 'F1 overlap')
            ensure(all(len(set(v['ids'])) == 16 and max(v['ids']) < 64 for v in t['arms'].values()), 'F1 budget')
    for n in PLAY:
        p = unseal(root/'f2'/(n+'.pred.json'))
        rows = [r for seq in p['training'].values() for r in seq['steps']]
        ensure(len(rows) == 24*len(trajectory.POLICIES) and len(p['rows']) == 48, 'F2 budget')
        ensure(all(q['novel'] == (q['key'] not in {s['key'] for s in rows}) and
                   q['new_screen'] == (q['screen'] not in {s['screen'] for s in rows})
                   for q in p['rows']), 'F2 novelty')
    for tag, info in read(root/'f3/inventory.json').items():
        rescore_grid(root/'f3', tag, info)
    print('F3  train-only forecasts and score tables match')
    for group, names in factors.GROUPS.items():
        for n in names:
            p = unseal(root/('f4-'+group)/(n+'.pred.json'))
            ensure(all(len(t) == 24 for t in p['history'].values()), 'F4 budget')
            ensure(all(s['a'] != s['b'] for s in p['steps']), 'F4 equal actions')
    for label, method, args in [('f1', clicks.analysis, (TAP,)), ('f2', trajectory.summary, (PLAY,)),
                                ('f4-earlier', fork.summary, (PLAY,)), ('f4-extra', fork.summary, (fork.AUX,)),
                                ('f5', value.summary, ()), ('f6', factors.summary, ()),
                                ('f6b', lambda d: crossover.summary(root, d), ()),
                                ('f6c', lambda d: capacity.summary(root, d), ()),
                                ('f7', lambda d: pairs.summary(root, d), ())]:
        calculated = method(root/label, *args)
        ensure(calculated == read(root/label/'scores.json'), 'score mismatch '+label)
        print(label, 'sealed predictions and score tables match')
    ensure(details(root) == expected['diagnostics'], 'diagnostic mismatch')
    ensure(extensions(root) == expected['clicks'], 'F7 cross-check mismatch')
    print(len(files), 'evidence files match the release reference')
