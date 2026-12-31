"""G5. Select one additional example, then evaluate all choices for diagnosis."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from statistics import mean
import sys
import numpy as np
from panels import digest,read,write
from program import Task,DEFAULT
from score import paired


def fit(demos,x,arms=('guided',)):
    solver=Task(dict(demos=demos,query=x))
    guesses={}
    for arm in arms:
        answers=solver.infer(arm)['answers']
        if answers:guesses[arm]=answers[0]['grid']
    return guesses


def plan(first,pool):
    evidence=[]
    for x in pool:
        preds=fit([first],x,DEFAULT)
        spread=int(np.count_nonzero(np.ptp(np.array(list(preds.values())),axis=0))) if preds else 0
        evidence.append(dict(spread=spread,dense=int(np.count_nonzero(x)),
                             old=digest(preds.get('guided')),voters=len(preds)))
    def top(k):
        return max(range(len(evidence)),key=lambda i:evidence[i][k])
    return dict(active=top('spread'),dense=top('dense'),passive=0),evidence


def trial(row):
    first,*others=[dict(input=d['input'],output=d['output']) for d in row['demos']]
    query=row['query']
    chosen,evidence=plan(first,[x['input'] for x in others])
    # The choice is fixed. Each replay sees only the chosen response plus the first example.
    guess=lambda ds:digest(fit(ds,query).get('guided'))
    early=guess([first])
    guesses=dict(first=early)
    for i,item in enumerate(others):
        r=evidence[i]
        r['survives']=r['old']==digest(item['output'])
        r['refit']=guess([first,item])
    for policy,i in chosen.items():
        r=evidence[i]
        guesses[policy]=r['refit']
        guesses[policy+'_retain']=early if r['survives'] else r['refit']
    guesses['all']=guess([first]+others)
    return dict(chosen=chosen,choices=evidence,predictions=guesses)


def forecast(source,out,jobs):
    x={k:r for k,r in read(source).items() if len(r['demos'])>=3}
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        forecasts=dict(zip(x,pool.map(trial,x.values(),chunksize=2),strict=True))
    write(out,forecasts)
    write(str(out)+'.seal',digest(forecasts))


def evaluate(source,labels,out):
    from score import unseal
    forecasts=unseal(source)
    y=read(labels)
    counts={'n':len(forecasts),'random_expected':0,'oracle':0,'different':0,'different_output':0}
    hits={name:set() for name in next(iter(forecasts.values()))['predictions']}
    for i,r in forecasts.items():
        correct=digest(y[i])
        success=[v['refit']==correct for v in r['choices']]
        counts['random_expected']+=mean(success)
        counts['oracle']+=int(any(success))
        counts['different']+=int(r['chosen']['active']!=0)
        counts['different_output']+=int(r['predictions']['active']!=r['predictions']['passive'])
        for name,pred in r['predictions'].items():
            if pred==correct:hits[name].add(i)
    counts['random_expected']=round(counts['random_expected'],3)
    counts['hits']={name:len(ids) for name,ids in hits.items()}
    counts['paired']=paired(hits['active'],hits['passive'])
    write(out,dict(report=counts,successes={name:sorted(ids) for name,ids in hits.items()}))
    print(counts)


if __name__=='__main__':
    if sys.argv[1]=='predict':forecast(sys.argv[2],Path(sys.argv[3]),int(sys.argv[4]))
    elif sys.argv[1]=='score':evaluate(*sys.argv[2:])
    else:raise ValueError(sys.argv[1])
