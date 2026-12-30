"""D2: synthesize relational observations without a prescribed pairing of directions."""
import argparse
from pathlib import Path
from itertools import combinations
import numpy as np

from induce import BASE, build, Induction
from observations import observe, sight, Field, DIRS
from experiment import predict, unseal, paired
from split import digest, read, dump

SINGLE, PAIR, SET = "point", "pair", "set"
LANGUAGES={'fixed':BASE,'single':BASE+(SINGLE,), 'pair':BASE+(SINGLE,PAIR),
           'sets':BASE+(SINGLE,PAIR,SET)}


def expand(grid):
    x=np.asarray(grid,dtype=int)
    bg=int(np.bincount(x.ravel()).argmax())
    fields=observe(x,BASE)
    pts=[sight(x,bg,*d) for d in DIRS]
    def add(f,name,arr,cost,copy=False):
        fields[Field(f,name,cost,copy)]=np.asarray(arr,dtype=np.int16).ravel()
    for i,(z,d) in enumerate(pts):
        add(SINGLE,'first%d'%i,z,3,True)
        add(SINGLE,'has%d'%i,d>0,2)
        add(SINGLE,'length%d'%i,d,4)
    for i,j in combinations(range(8),2):
        (a,d),(b,e)=pts[i],pts[j]
        both=(d>0)&(e>0)
        name='(%d,%d)'%(i,j)
        add(PAIR,'both'+name,both,3)
        add(PAIR,'equal'+name,both&(a==b),3)
        add(PAIR,'equidistant'+name,both&(d==e),4)
        add(PAIR,'closer'+name,np.where((d>0)&((e==0)|(d<=e)),a,b),4,True)
    for length in range(2,5):
        for idx in combinations(range(8),length):
            name='('+','.join(map(str,idx))+')'
            values,distances=zip(*(pts[i] for i in idx))
            v=np.stack(values)
            d=np.stack(distances)
            add(SET,'visible'+name,(d>0).sum(0),length+2)
            if length>2:
                pos=np.where(d>0,d,999).argmin(0)
                add(SET,'closest'+name,np.take_along_axis(v,pos[None],axis=0)[0],length+2,True)
    return fields


def infer(row):
    if set(row)!={'demos','query'}:
        raise ValueError('unexpected metadata')
    grids=[np.array(d['input']) for d in row['demos']]+[np.array(row['query'])]
    labels=np.concatenate([np.array(d['output']).ravel() for d in row['demos']])
    bank=build([expand(x) for x in grids],grids,labels)
    answers={}
    for name,families in LANGUAGES.items():
        model=Induction(bank,len(labels),(families,families))
        pred,meta=model.solve(grids[-1])
        answers[name]=dict(pred=digest(pred) if pred is not None else None,**meta)
    return answers


def run(data,out,jobs):
    predict(data/'confirm.json',out/'composition',jobs,infer)
    res=unseal(out/'composition')['rows']
    lab=read(data/'confirm.labels.json')
    prior=unseal(out/'confirm')['rows']
    assert all(prior[k]['fixed']['pred']==v['fixed']['pred'] for k,v in res.items())
    solved={m:{k for k,z in res.items() if z[m]['pred']==digest(lab[k])} for m in LANGUAGES}
    report={}
    for name,hits in solved.items():
        uses={f:sum(f in res[k][name]['used'] for k in hits) for f in [SINGLE,PAIR,SET]}
        report[name]=dict(solved=sorted(hits),hit=len(hits),
                          fit=sum(v[name]['pred'] is not None for v in res.values()),
                          vs_direction_only=paired(hits,solved['single']),uses=uses,
                          mean_tests=round(sum(row[name]['tests'] for row in res.values())/len(res),2))
    dump(out/'composition-score.json',report)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('data_dir',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--jobs',type=int,default=4)
    args=p.parse_args()
    for k,r in run(args.data_dir,args.out,args.jobs).items():
        print(k,{key:v for key,v in r.items() if key!='solved'})
