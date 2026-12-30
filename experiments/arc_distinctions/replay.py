"""A1. One-step prequential prediction on a fixed list of old ARC3 recordings.
Never opens game internals or simulates an unobserved action.
"""
from collections import defaultdict, Counter
from hashlib import sha256
import argparse
import json
from pathlib import Path

import numpy as np

from split import read, dump, digest

HERE=Path(__file__).resolve().parent
COLORS=16


def observe(data):
    x=np.asarray(data['frame'][-1],dtype=int)
    if x.shape!=(64,64) or x.min()<0 or x.max()>=COLORS:
        raise ValueError("frame")
    return x,data["levels_completed"],data["state"],data["available_actions"]


def effect(prev,cur):
    x,y=prev[0],cur[0]
    diff=x!=y
    changes=np.bincount(x[diff]*16+y[diff],minlength=256)
    return cur[1]-prev[1],cur[2],tuple((int(i),int(changes[i])) for i in np.flatnonzero(changes))


def contacts(x):
    item=np.zeros((16,4,16),dtype=np.int32)
    for axis in (0,1):
        a,b=np.take(x,range(1,64),axis),np.take(x,range(63),axis)
        mask=a!=b
        counts=np.bincount(a[mask]*16+b[mask],minlength=256).reshape(16,16)
        item[:,2*axis,:]=counts
        item[:,2*axis+1,:]=counts.T
    return item


def top(values,fallback):
    return values.most_common(1)[0][0] if values else fallback


class History:
    """Task-specific splits are proposed only where the same action has conflicting effects."""
    def __init__(self):
        self.table=[defaultdict(Counter) for _ in range(21)]
        self.misses=[0]*21
        self.penalties=[0,1,2,3,1]+[3]*16
        self.last=None
        self.past=defaultdict(list)
        self.choices=Counter()
        self.quality=Counter()

    def refine(self,key,features,base):
        cases=self.past.get(key,[])
        if len(cases)<3:
            return base,None
        vals=Counter(y for x,y in cases)
        if len(vals)<2:
            return base,None
        table=np.stack([x for x,y in cases])
        # Branch on one ordered color, direction and unlike neighbor color count.
        best=max(vals.values())
        chosen=None
        result=base
        for j in np.flatnonzero(np.ptp(table,axis=0)):
            parts=defaultdict(Counter)
            for feature,answer in cases:
                parts[feature[j]][answer]+=1
            # Only accept when gains exceed the cost of additional table entries.
            net=sum(max(v.values()) for v in parts.values())-(len(parts)-1)
            if net>best:
                best=net
                chosen=int(j)
                result=top(parts.get(features[j]),base)
        return result,chosen

    def predict(self,obs,action):
        matrix=contacts(obs[0])
        context=(obs[1],action)
        keys=[(),action,context,(context,self.last),None]
        keys.extend((context,a.tobytes()) for a in matrix)
        guesses=[]
        for i,(bank,k) in enumerate(zip(self.table,keys)):
            if i==4 and self.last is not None:
                guesses.append(self.last)
            else:
                fallback=guesses[min(i-1,2)] if guesses else (0,obs[2],())
                guesses.append(top(bank.get(k),fallback))
        def best(n):
            return guesses[min(range(n),key=lambda j:(self.misses[j]+self.penalties[j],j))]
        features=matrix.ravel()
        refined,j=self.refine(context,features,guesses[2])
        forecasts=dict(action=guesses[1],level_action=guesses[2],basic=best(5),
                       legacy=best(21),conditional=refined)
        # Expert selection uses only past losses, ties favor the prior method.
        pick=min(['legacy','conditional'],key=lambda n:self.quality[n])
        forecasts['switch']=forecasts[pick]
        return (keys,guesses,features,j,forecasts)

    def update(self,ticket,outcome):
        keys,guesses,feat,j,forecasts=ticket
        if j is not None:
            self.choices[j]+=1
        self.past[keys[2]].append((feat,outcome))
        for i,(k,g) in enumerate(zip(keys,guesses)):
            self.misses[i]+=int(g!=outcome)
            if i!=4:
                self.table[i][k][outcome]+=1
        self.last=outcome
        for name,g in forecasts.items():
            self.quality[name]+=int(g!=outcome)


def replay(path):
    state=History()
    prev=None
    game=None
    steps=[]
    for line in path.read_text().splitlines():
        record=json.loads(line)['data']
        if game is None:
            game=record['game_id']
        if game!=record['game_id']:
            raise ValueError("mixed games")
        action=record['action_input']
        if action['id']=='RESET':
            prev=observe(record)
            state.last=None
            continue
        token=int(action['id'].removeprefix('ACTION'))
        if prev is None or prev[2]!='NOT_FINISHED' or token not in prev[3] or action.get('data'):
            raise ValueError('unexpected transition or action arguments')
        ticket=state.predict(prev,token)
        forecast=ticket[-1]
        # First access to the outcome fields of this transition.
        cur=observe(record)
        answer=effect(prev,cur)
        steps.append(dict(hit={k:g==answer for k,g in forecast.items()},action=token,
                          answer=digest(answer),split=ticket[3]))
        state.update(ticket,answer)
        prev=cur
    hits={name:sum(s['hit'][name] for s in steps) for name in steps[0]['hit']}
    return dict(game=game,n=len(steps),hits=hits,conditional_steps=sum(state.choices.values()),steps=steps)


def run(source,out):
    expected={x['sha256'] for x in read(HERE/'traces.json')['recordings']}
    files={sha256(p.read_bytes()).hexdigest():p for p in source.rglob('*.jsonl')}
    if expected-files.keys():
        raise ValueError("recording snapshot incomplete")
    results={k:replay(files[k]) for k in sorted(expected)}
    def summary(items):
        hits=Counter()
        gains=losses=0
        for row in items:
            hits.update(row['hits'])
            for step in row['steps']:
                a,b=step['hit']['conditional'],step['hit']['legacy']
                gains+=int(a and not b)
                losses+=int(b and not a)
        return dict(n=sum(s['n'] for s in items),splits=sum(s['conditional_steps'] for s in items),
                    hits=dict(hits),gains=gains,losses=losses)
    report={'all':summary(list(results.values()))}
    for game in sorted(set(r['game'] for r in results.values())):
        report[game]=summary([r for r in results.values() if r['game']==game])
    dump(out/'replay.json',results)
    dump(out/'replay-score.json',report)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument("traces",type=Path)
    p.add_argument("out",type=Path)
    args=p.parse_args()
    print(run(args.traces,args.out))
