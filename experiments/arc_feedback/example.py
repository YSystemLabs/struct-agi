"""Inspect a worked F4 example selected after scoring. Never imported by the solver."""
from argparse import ArgumentParser
from pathlib import Path
import json
import numpy as np

from common import unseal, read, digest
from fork import create, prepare, ticket, predictions, input_key
from world import View, template


def reconstruct(args):
    base = args.evidence/'f4-extra'
    name, i = 'pb01', 3
    log = unseal(base/(name+'.pred.json'))
    slot = log['steps'][i]
    model, history = prepare(args, name, 'rnd')
    if digest(history) != digest(log['history']['rnd']):
        raise ValueError('wrong training history')
    env = create(args, name)
    for step in slot['prefix']:
        env.step(step)
    if input_key(env.obs) != slot['state']:
        raise ValueError('wrong prefix')
    q = View(env.obs)
    result = dict(game=name, prefix=slot['prefix'], new_screen=slot['new_screen'], actions=[])
    outcomes = []
    for a in (slot['a'], slot['b']):
        options = predictions(model, q, a)
        outcomes.append(options)
        old = model.past[a[0]][int(np.argmin(model.proximity(q, a)))]
        changes = []
        for code, n in old.edits:
            counts = model.counts[a[0], code, n]
            k, shape = template(len(counts), (code, n), counts)
            anchor = q.origins(a)[k]
            coords = np.frombuffer(shape, dtype=np.int8).reshape(-1, 2).astype(np.int16)+anchor
            src, dst = divmod(code, 16)
            r, c = coords.T
            if not (np.all(q.x[r, c] == src) and np.all(options['relative'][0][r, c] == dst)):
                raise ValueError('color mismatch')
            changes.append(dict(colors=[src, dst], count=n, reference=k, anchor=anchor,
                                support=counts[k, shape], first_rc=coords.min(0).tolist(),
                                last_rc=coords.max(0).tolist()))
        result['actions'].append(dict(action=a, edits=changes))
    truth = read(base/(name+'.truth.json'))[i]
    result['difference_pixels'] = truth['diff']
    for mode in ('relative', 'origin'):
        pred = ticket(outcomes[0][mode], outcomes[1][mode])
        if pred != slot['forecasts']['rnd'][mode]:
            raise ValueError('reference prediction mismatch')
        result[mode] = dict(both=pred['frames'] == truth['frames'], contrast=pred['delta'] == truth['delta'])
    return result


if __name__ == '__main__':
    p = ArgumentParser(description=__doc__)
    p.add_argument('--engine', type=Path, required=True)
    p.add_argument('--community', dest='extra', type=Path, required=True)
    p.add_argument('--evidence', type=Path, required=True)
    print(json.dumps(reconstruct(p.parse_args()), indent=2))
