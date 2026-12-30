"""G1, exploratory. Learn a necessary condition for which pixels may change."""
from pathlib import Path
from itertools import combinations
from random import Random
import argparse
from collections import Counter

import numpy as np

from experiment import paired, predict, unseal
from split import read, dump, digest
from induce import learn, build, Induction
from compose import expand, LANGUAGES
from transfer import external, generate, make_grid


def roles(grid):
    x=np.asarray(grid)
    return x!=np.bincount(x.ravel()).argmax()


def domain(demos):
    allowed=set()
    for item in demos:
        x=np.asarray(item['input'])
        changed=x!=item['output']
        allowed.update(roles(x)[changed].tolist())
    return sorted(allowed)


def protect(demos,query,answer):
    if answer is None:
        return None
    allowed=domain(demos)
    return np.where(np.isin(roles(query),allowed),answer,query).tolist()


def infer(row):
    if set(row)!={'demos','query'}:
        raise ValueError("unexpected fields")
    demos,x=row['demos'],row['query']
    full=learn(demos,x,['full'])['full'][0]
    images=[np.array(p['input']) for p in demos]+[np.array(x)]
    targets=np.concatenate([np.ravel(p['output']) for p in demos])
    bank=build([expand(g) for g in images],images,targets)
    lang=LANGUAGES['pair']
    pair=Induction(bank,len(targets),(lang,lang)).solve(images[-1])[0]
    result={'domain':domain(demos)}
    for m,g in [('full',full),('pair',pair)]:
        result[m]=digest(g) if g is not None else None
        result[m+'_guard']=digest(protect(demos,x,g)) if g is not None else None
    return result


class Density:
    """Change only the probability of the occupancy draw in transfer.make_grid."""
    def __init__(self,rng,density):
        self.density=density
        self.rng=rng
        self.randrange=rng.randrange
        self.choice=rng.choice

    def random(self):
        # The generator compares this draw against .16.
        return self.rng.random()*.16/self.density


def shifted():
    rng=Random(81273)
    train,test=Density(rng,.10),Density(rng,.32)
    result={}
    for i,j in combinations(range(8),2):
        for equal in (0,1):
            for n in range(3):
                demos=[make_grid(train,(i,j),(1,2,3),equal) for _ in range(3)]
                result[f"{i}{j}-{equal}-{n}"]=demos+[make_grid(test,(i,j),(4,5,6),equal)]
    return result


def run(arc2,concept,root,jobs):
    out=root/'extra'
    ext,_=external(arc2,concept)
    report={}
    for name,bank in [('confirm',None),('concept',ext),('generated',generate()),('shifted',shifted())]:
        if name=='confirm':
            prompts=read(root/'data/confirm.json')
            answers=read(root/'data/confirm.labels.json')
            source=unseal(root/'confirm')['rows']
            d2=unseal(root/'composition')['rows']
            prior={k:dict(full=v['full']['pred'],pair=d2[k]['pair']['pred']) for k,v in source.items()}
        else:
            prompts={k:dict(demos=v[:-1],query=v[-1]['input']) for k,v in bank.items()}
            answers={k:v[-1]['output'] for k,v in bank.items()}
            prior=unseal(out/name)['rows'] if name!='shifted' else None
        path=out/(name+'-guard-prompts.json')
        dump(path,prompts)
        stem=out/(name+'-guard')
        predict(path,stem,jobs,infer)
        rows=unseal(stem)['rows']
        data={'n':len(rows),'scopes':dict(Counter(str(p['domain']) for p in rows.values()))}
        for m in ['full','pair']:
            if prior:
                assert all(v[m]==prior[k][m] for k,v in rows.items())
            a={k for k,v in rows.items() if v[m]==digest(answers[k])}
            b={k for k,v in rows.items() if v[m+'_guard']==digest(answers[k])}
            changed=sum(v[m]!=v[m+'_guard'] for v in rows.values())
            data[m]=dict(old=len(a),new=len(b),changed=changed,**paired(b,a))
        report[name]=data
    dump(out/'guard-score.json',report)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('arc2',type=Path)
    p.add_argument('concept',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--jobs',type=int,default=4)
    a=p.parse_args()
    for name,v in run(a.arc2,a.concept,a.out,a.jobs).items():
        print(name,{k:(v[k]['old'],v[k]['new'],v[k]['changed']) for k in ['full','pair']})
