"""Repeat G4 with a density-matched and label-unscreened observation pool."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from random import Random
from itertools import chain
import sys

from panels import write,digest
from interval import Board,AXES,PREDICATES
from scope import learn,measure,summarize
from oracle import target,tasks,RULES

SEEDS=(562701,562702,562703,562704)


def run(seed):
    rand=Random(seed+785103)
    out={'original':{},'matched':{}}
    for key,dirs,name,samples,_ in tasks(seed):
        x=samples[0][0]
        cells=list(chain.from_iterable(x))
        w=len(x[0])
        altered=[x]
        for _ in range(6):
            shuffled=rand.sample(cells,len(cells))
            altered.append([shuffled[i:i+w] for i in range(0,len(cells),w)])
        for mode,grids in [('original',[t[0] for t in samples[:-1]]),('matched',altered)]:
            pool=[Board(grid) for grid in grids]
            res=learn(pool,lambda i:target(grids[i],dirs,name))
            q=Board(samples[-1][0])
            pred={a:dict(taken=ids,**measure(bs,q)) for a,(ids,bs) in res.items()}
            truth=q.label(samples[-1][1])
            choice=sum(1<<AXES.index(t) for t in dirs)
            for arm,(_,bs) in res.items():
                if not any(PREDICATES[t.predicate]==name and not (t.lo & ~choice or choice & ~t.hi)
                           for t in bs):raise ValueError(('excluded hidden model',key,arm))
                p=pred[arm]
                p['wrong']=(p['lower'] & ~truth | truth & ~p['upper']).bit_count()
                if p['wrong']:raise ValueError(('unsound deduction',key,arm))
            if mode=='matched' and pred['dense']!=pred['passive']:raise ValueError('mismatch')
            out[mode][str(seed)+'-'+key]=dict(predicate=name,forecasts=pred,signature=digest(grids))
    return out


def repeat(jobs):
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        runs=list(pool.map(run,SEEDS))
    data={}
    for mode in ['original','matched']:
        rows={k:v for trial in runs for k,v in trial[mode].items()}
        report=summarize(rows)
        by_seed={str(s):summarize(t[mode]) for s,t in zip(SEEDS,runs)}
        family={n:summarize({k:v for k,v in rows.items() if v['predicate']==n}) for n in RULES}
        data[mode]=dict(report=report,by_seed=by_seed,family=family,cases=rows)
        print(mode,report,flush=True)
    return data


if __name__=='__main__':
    write(Path(sys.argv[1]),repeat(int(sys.argv[2])))
