"""G2. Preserve edits supported by either of two source descriptions."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
import argparse

import numpy as np

from guard import roles,domain,shifted
from split import dump,read,digest
from experiment import unseal,seal,paired
from transfer import generate,external
from induce import learn,Induction,build
from compose import expand, LANGUAGES


def preserve(demos,query,pred):
    sources=set()
    for p in demos:
        x=np.asarray(p['input'])
        sources.update(x[x!=p['output']].tolist())
    ok=np.isin(roles(query),domain(demos)) | np.isin(query,sorted(sources))
    return np.where(ok,pred,query).tolist()


def reconsider(row):
    demos,query=row['demos'],row['query']
    x=[np.array(p['input']) for p in demos]+[np.array(query)]
    target=np.concatenate([np.ravel(p['output']) for p in demos])
    lang=LANGUAGES['pair']
    bank=build([expand(g) for g in x],x,target)
    pair=Induction(bank,len(target),(lang,lang)).solve(x[-1])[0]
    full=learn(demos,query,['full'])['full'][0]
    return {k:(digest(v),digest(preserve(demos,query,v))) if v is not None else (None,None)
            for k,v in [('full',full),('pair',pair)]}


def run(arc2,concept,root,jobs=4):
    out=root/'extra'
    report={}
    all_rows={}
    for name in ['confirm','concept','generated','shifted']:
        prior=unseal(out/(name+'-guard'))['rows']
        ps=read(out/(name+'-guard-prompts.json'))
        moved=[k for k,v in prior.items() if any(v[m]!=v[m+'_guard'] for m in ['full','pair'])]
        with ProcessPoolExecutor(max_workers=jobs) as pool:
            reruns=dict(zip(moved,pool.map(reconsider,[ps[k] for k in moved]),strict=True))
        guesses={}
        for k,v in prior.items():
            guesses[k]={}
            for m in ['full','pair']:
                original,new=reruns[k][m] if k in reruns else (v[m],v[m])
                if original!=v[m]:
                    raise ValueError('raw prediction no longer matches')
                guesses[k][m]=new
        all_rows[name]=guesses
    seal(all_rows,out/'veto')
    groups=unseal(out/'veto')
    for name,rows in groups.items():
        prior=unseal(out/(name+'-guard'))['rows']
        if name=='confirm':
            ans=read(root/'data/confirm.labels.json')
        else:
            src={'generated':generate,'shifted':shifted,'concept':lambda:external(arc2,concept)[0]}[name]()
            ans={k:p[-1]['output'] for k,p in src.items()}
        data={}
        for m in ['full','pair']:
            a={k for k,v in prior.items() if v[m]==digest(ans[k])}
            b={k for k,v in rows.items() if v[m]==digest(ans[k])}
            changed=sum(rows[k][m]!=prior[k][m] for k in rows)
            data[m]=dict(old=len(a),new=len(b),changed=changed,**paired(b,a))
        report[name]=data
    dump(out/'veto-score.json',report)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('arc2',type=Path)
    p.add_argument('concept',type=Path)
    p.add_argument('out',type=Path)
    a=p.parse_args()
    print(run(a.arc2,a.concept,a.out))
