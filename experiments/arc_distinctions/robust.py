"""Post-hoc stress test: rotate the held-out train pair for the locked 520 IDs."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from experiment import seal, unseal, paired
from split import read, dump, digest, eligible
from induce import learn
from compose import infer

MAIN = ['local','fixed','full','no_group','shuffle']
ALL = MAIN + ['single','pair']


def fold(prompt):
    demos=prompt["demos"]
    if not eligible(demos):
        return {k:None for k in ALL}
    forecasts=learn(demos,prompt["query"],MAIN)
    ret={m:digest(g) if g is not None else None for m,(g,info) in forecasts.items()}
    composed=infer(prompt)
    assert ret['fixed']==composed['fixed']['pred']
    ret.update({m:composed[m]['pred'] for m in ['single','pair']})
    return ret


def run(data,out,jobs):
    prompts,answers=read(data/'confirm.json'),read(data/'confirm.labels.json')
    locked=unseal(out/'confirm')['rows']
    extra=unseal(out/'composition')['rows']
    ids,requests,golds=[],[],{}
    for k,row in prompts.items():
        pairs=row['demos']+[dict(input=row['query'],output=answers[k])]
        golds[k]=[digest(p['output']) for p in pairs]
        for i,p in enumerate(pairs[:-1]):
            ids.append((k,i))
            requests.append(dict(demos=pairs[:i]+pairs[i+1:],query=p['input']))
    results={k:[] for k in prompts}
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        for (k,i),guess in zip(ids,pool.map(fold,requests,chunksize=2),strict=True):
            assert len(results[k])==i
            results[k].append(guess)
    for k in results:
        results[k].append({m:(locked[k] if m in MAIN else extra[k])[m]['pred'] for m in ALL})
    seal(results,out/'rotation')
    results=unseal(out/'rotation')
    solved={}
    counts={}
    for m in ALL:
        counts[m]={k:sum(v[m]==y for v,y in zip(results[k],ys,strict=True))
                   for k,ys in golds.items()}
        solved[m]={k for k,n in counts[m].items() if n==len(golds[k])}
    report=dict(n=len(results),pairs=sum(map(len,golds.values())),methods={
        m:dict(all_correct=len(solved[m]),correct_pairs=sum(counts[m].values()),
               solved=sorted(solved[m]),gains_over_fixed=paired(solved[m],solved['fixed']))
        for m in ALL},composition=paired(solved['pair'],solved['single']))
    dump(out/'rotation-score.json',report)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('data',type=Path)
    p.add_argument('out',type=Path)
    p.add_argument('--jobs',type=int,default=4)
    args=p.parse_args()
    report=run(args.data,args.out,args.jobs)
    print(report['n'],report['pairs'],{k:(r['all_correct'],r['correct_pairs']) for k,r in report['methods'].items()})
