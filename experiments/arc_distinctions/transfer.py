"""External ConceptARC check and held-palette directional transfer challenge."""
from collections import Counter
from pathlib import Path
from random import Random
from itertools import combinations
import argparse
import numpy as np

from experiment import predict, unseal, paired
from split import dump, digest, read, eligible, load
from induce import learn
from compose import infer as composed

OFFSETS=((-1,0),(1,0),(0,-1),(0,1),(-1,-1),(1,1),(-1,1),(1,-1))


def bank_from(path):
    if path.is_file():
        return load(path)
    paths=[p for p in (path/'corpus').glob('*/*.json') if p.stem.endswith(('7','8','9','10'))]
    return {p.relative_to(path).as_posix():read(p)['train'] for p in sorted(paths)}


def external(arc2,concept):
    base=load(arc2)
    other=bank_from(concept)
    if len(other)!=64:
        raise ValueError("expected 64 files")
    seen=Counter(digest(p['input']) for pairs in [*base.values(),*other.values()] for p in pairs)
    bank,omitted={},{}
    for k,pairs in sorted(other.items()):
        if not eligible(pairs[:-1]):
            omitted[k]='size_or_no_demo'
        elif seen[digest(pairs[-1]['input'])]>1:
            omitted[k]='repeat_input'
        else:
            bank[k]=pairs
    return bank,omitted


def make_grid(rng,idx,palette,match):
    def find(x,i,j,d):
        a,b=OFFSETS[d]
        i+=a
        j+=b
        while 0<=i<len(x) and 0<=j<len(x[0]):
            if x[i][j]:
                return x[i][j]
            i+=a
            j+=b
        return None
    while True:
        h,w=rng.randrange(9,15),rng.randrange(9,15)
        x=[[rng.choice(palette) if rng.random()<.16 else 0 for _ in range(w)] for _ in range(h)]
        y=[row[:] for row in x]
        pos,neg=0,0
        for i,j in np.ndindex(h,w):
            if x[i][j]:
                continue
            a,b=[find(x,i,j,d) for d in idx]
            if a and b:
                if not match or a==b:
                    y[i][j]=9
                    pos+=1
                else:
                    neg+=1
        # Every input offers at least two positive locations. Same-color tasks
        # also include a negative witness for the weaker "both visible" rule.
        if pos>=2 and (not match or neg):
            return dict(input=x,output=y)


def generate():
    rng=Random(421963)
    result={}
    for a,b in combinations(range(8),2):
        axis="axis" if a//2==b//2 else "other"
        for m in [0,1]:
            for n in range(3):
                key=f"{axis}-{a}{b}-{m}-{n}"
                result[key]=[make_grid(rng,(a,b),p,m) for p in [(1,2,3)]*3+[(4,5,6)]]
    return result


def combined(row):
    base=learn(**row,arms=['local','fixed','full','no_group'])
    r={k:digest(v) if v is not None else None for k,(v,meta) in base.items()}
    additional=composed(row)
    assert r['fixed']==additional['fixed']['pred']
    r.update({k:additional[k]['pred'] for k in ['single','pair','sets']})
    return r


def run(arc2,concept,out,jobs=4):
    out.mkdir(parents=True,exist_ok=True)
    ext,omitted=external(arc2,concept)
    report={'omitted':omitted}
    for group,bank in [('concept',ext),('generated',generate())]:
        stem=out/group
        prompts={k:dict(demos=pairs[:-1],query=pairs[-1]['input']) for k,pairs in bank.items()}
        path=out/(group+'-prompts.json')
        dump(path,prompts)
        predict(path,stem,jobs,combined)
        forecasts=unseal(stem)['rows']
        actual={k:digest(pairs[-1]['output']) for k,pairs in bank.items()}
        def summary(keys):
            solved={m:{k for k in keys if forecasts[k][m]==actual[k]} for m in next(iter(forecasts.values()))}
            return dict(n=len(keys),hits={m:len(v) for m,v in solved.items()},
                        vs_single=paired(solved['pair'],solved['single']))
        def category(k):
            return k.split('/')[1] if group=='concept' else (k.split('-')[0]+'-'+k.split('-')[2])
        report[group]=dict(total=summary(bank.keys()),gold=digest(actual),
                           groups={tag:summary([k for k in bank if category(k)==tag])
                                   for tag in sorted(set(map(category,bank)))},
                           cases={k:{m:g==actual[k] for m,g in row.items()} for k,row in forecasts.items()})
    dump(out/'transfer-score.json',report)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('arc2',type=Path)
    p.add_argument('conceptarc',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--jobs',type=int,default=4)
    a=p.parse_args()
    r=run(a.arc2,a.conceptarc,a.out,a.jobs)
    for k in ['concept','generated']:
        print(k,r[k]['total']['n'],r[k]['total']['hits'])
