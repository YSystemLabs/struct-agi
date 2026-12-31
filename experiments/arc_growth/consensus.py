"""A2. Causal order within each recording, no game internals."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import sys

import numpy as np
from panels import read,write,digest

D1=Path(__file__).resolve().parents[1]/'arc_distinctions'
sys.path.insert(1,str(D1))
from replay import observe,effect,History


def recordings(root):
    expected={x['sha256'] for x in read(D1/'traces.json')['recordings']}
    paths={sha256(p.read_bytes()).hexdigest():p for p in root.rglob('*.jsonl')}
    if not expected<=paths.keys():raise ValueError('missing recordings')
    return {s:paths[s] for s in sorted(expected)}


def compatible(cases,current):
    """For an exact separator, return its answer at the current feature, or None."""
    if len({y for x,y in cases})<2:return []
    matrix=np.stack([x for x,y in cases])
    out=[]
    for j in np.flatnonzero(np.ptp(matrix,axis=0)):
        table={}
        for x,y in cases:
            if table.setdefault(x[j],y)!=y:break
        else:
            support=int(np.count_nonzero(matrix[:,j]==current[j]))
            out.append((int(j),table.get(current[j]),support))
    return out


def decide(candidates):
    if not candidates:return {}
    bets={}
    known=[r for r in candidates if r[1] is not None]
    if known:bets['single']=known[0][1]
    if len(known)==len(candidates) and len({v[1] for v in known})==1:
        bets['agreement']=known[0][1]
        if min(v[2] for v in known)>=2:bets['twice']=known[0][1]
    return bets


def play(path):
    game=prev=None
    state=History()
    steps=[]
    for line in path.read_text().splitlines():
        r=json.loads(line)['data']
        if game is None:game=r['game_id']
        if game!=r['game_id']:raise ValueError('mixed game')
        a=r['action_input']
        if a['id']=='RESET':
            prev=observe(r)
            state.last=None
            continue
        token=int(a['id'].removeprefix('ACTION'))
        if prev is None or prev[2]!='NOT_FINISHED' or token not in prev[3] or a.get('data'):
            raise ValueError('unexpected transition')
        ticket=state.predict(prev,token)
        f= ticket[-1]
        terms=compatible(state.past.get(ticket[0][2],[]),ticket[2])
        alternatives=decide(terms)
        bets={k:alternatives.get(k,f['conditional']) for k in ('single','agreement','twice')}
        bets.update({k:f[k] for k in ('conditional','legacy')})
        # Only now read the outcome.
        cur=observe(r)
        y=effect(prev,cur)
        steps.append(dict(answer=digest(y),forecasts={k:digest(v) for k,v in bets.items()},
                          split_count=len(terms),covered=sorted(alternatives),action=token))
        state.update(ticket,y)
        prev=cur
    return dict(game=game,steps=steps)


def summary(steps):
    result={'n':len(steps),'separable':sum(bool(t['split_count']) for t in steps)}
    for k in steps[0]['forecasts']:
        hit=lambda t,a:t['forecasts'][a]==t['answer']
        won=sum(hit(t,k) and not hit(t,'conditional') for t in steps)
        lost=sum(not hit(t,k) and hit(t,'conditional') for t in steps)
        result[k]=dict(hits=sum(hit(t,k) for t in steps),wins=won,losses=lost,net=won-lost,
                       fires=sum(k in t['covered'] for t in steps))
    return result


def run(root):
    traces={key:play(path) for key,path in recordings(root).items()}
    report={'all':summary([t for r in traces.values() for t in r['steps']])}
    for game in sorted({r['game'] for r in traces.values()}):
        report[game]=summary([t for r in traces.values() if r['game']==game for t in r['steps']])
    for v in traces.values():v['report']=summary(v['steps'])
    return dict(traces=traces,report=report)


if __name__=='__main__':
    res=run(Path(sys.argv[1]))
    write(sys.argv[2],res)
    print(res['report'])
