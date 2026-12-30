"""D1. Prediction uses only a prompts file. Reopen committed hashes before scoring."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from math import comb
from statistics import mean
from hashlib import sha256
import argparse

from split import digest, dump, read
from induce import learn, execute


def run_case(row):
    if set(row) != {'demos','query'}:
        raise ValueError("label or metadata in prompt")
    res = learn(**row)
    result = {k: dict(pred=digest(v) if v is not None else None,**meta)
              for k,(v,meta) in res.items()}
    demos,query=row['demos'],row['query']
    prog=result['full'].get('program')
    if prog:
        assert all(execute(prog,p['input'])==p['output'] for p in demos)
        assert execute(prog,query)==res['full'][0]
    if len(demos)>1:
        guess,meta=learn(demos[:-1],query,['full'])['full']
        prefix=meta.get('program')
        conflict=bool(prefix and execute(prefix,demos[-1]['input'])!=demos[-1]['output'])
        result['prefix']=dict(pred=digest(guess) if prefix else None,
                              available=True,conflict=conflict,**meta)
        result['guarded']=result['prefix'] if prefix and not conflict else result['full']
    else:
        result['prefix']=dict(result['full'],available=False,conflict=False)
        result['guarded']=result['full']
    return result


def seal(data, stem):
    dest=Path(str(stem)+'.json')
    lock=Path(str(stem)+'.sha256')
    if dest.exists() or lock.exists():
        raise FileExistsError(str(stem))
    dump(dest,data)
    with lock.open('x') as fp:
        fp.write(sha256(dest.read_bytes()).hexdigest()+'  '+dest.name+'\n')


def unseal(stem):
    dest=Path(str(stem)+'.json')
    expected=Path(str(stem)+'.sha256').read_text().split()[0]
    if sha256(dest.read_bytes()).hexdigest()!=expected:
        raise ValueError("prediction hash mismatch")
    return read(dest)


def predict(prompts, stem, jobs, fn=run_case):
    rows=read(prompts)
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        outputs=dict(zip(rows,pool.map(fn,rows.values(),chunksize=2),strict=True))
    seal(dict(prompts=digest(rows),rows=outputs),stem)


def sign(w,l):
    n=w+l
    return round(min(1.0,2*sum(comb(n,i) for i in range(min(w,l)+1))/(1<<n)),9)


def paired(a,b):
    win,loss=sorted(a-b),sorted(b-a)
    return dict(gained=win,lost=loss,net=len(win)-len(loss),p=sign(len(win),len(loss)))


def evaluate(data,answers):
    if data['rows'].keys()!=answers.keys():
        raise ValueError("different tasks")
    rows=data['rows']
    names=list(next(iter(rows.values())))
    hits={k:{i for i,row in rows.items() if row[k]['pred']==digest(answers[i])} for k in names}
    report={}
    for k in names:
        entries=[row[k] for row in rows.values()]
        report[k]=dict(n=len(rows),hit=len(hits[k]),solved=sorted(hits[k]),
                       fit=sum(e['pred'] is not None for e in entries),
                       mean_tests=round(mean(e['tests'] for e in entries),2),
                       mean_comparisons=round(mean(e['comparisons'] for e in entries),2),
                       mean_raw_tests=round(mean(e['raw_tests'] for e in entries),2),
                       max_tests=max(e['tests'] for e in entries),
                       **paired(hits['full'],hits[k]))
    return report


def score(stem,labels,out):
    data=unseal(stem)
    results=evaluate(data,read(labels))
    dump(out,results)
    for k,r in results.items():
        print(k,r['hit'],'/',r['n'],'fit',r['fit'],'full gains',len(r['gained']),
              'losses',len(r['lost']),'p',r['p'],'avg tests',r['mean_tests'])


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    sub=parser.add_subparsers(dest='step',required=True)
    p=sub.add_parser('predict')
    p.add_argument('prompts')
    p.add_argument('stem')
    p.add_argument('--jobs',type=int,default=4)
    p=sub.add_parser('score')
    p.add_argument('stem')
    p.add_argument('answers')
    p.add_argument('out')
    a=parser.parse_args()
    if a.step=='predict':
        predict(a.prompts,a.stem,a.jobs)
    else:
        score(a.stem,a.answers,a.out)
