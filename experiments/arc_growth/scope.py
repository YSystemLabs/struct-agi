"""Fixed G4 trials, independent validation and post-hoc scope audit."""
from collections import Counter
from pathlib import Path
import sys
from panels import read,write,digest
from score import paired
from interval import Board,AXES,PREDICATES,choose,infer,envelope,bounds
from oracle import tasks


def learn(pool,reveal):
    seen=[0]
    data={0:pool[0].label(reveal(0))}
    cache={}
    def fit(ids,propagate=True):
        key=tuple(sorted(ids)),propagate
        if key not in cache:
            for i in ids:
                if i not in data:data[i]=pool[i].label(reveal(i))
            cache[key]=infer([(pool[i],data[i]) for i in ids],propagate)
        return cache[key]
    outcomes={'first':(seen,fit(seen))}
    for policy in ('passive','dense','active'):
        taken=[0]
        for _ in range(2):
            taken.append(choose(policy,pool,taken,fit(taken)))
        outcomes[policy]=(taken,fit(taken))
        if policy=='passive':outcomes['cross']=(taken,fit(taken,False))
    ids=list(range(len(pool)))
    outcomes['all']=(ids,fit(ids))
    return outcomes


def measure(bands,q):
    lo,hi=envelope(bands)
    yes,maybe=bounds(bands,q)
    return dict(axes_fixed=len(q.axes)-(hi^lo).bit_count(),exact=int(lo==hi),
                forced=lo,possible=hi,rules=[PREDICATES[t.predicate] for t in bands],
                one=int(len(bands)==1),complete=int(yes==maybe),n=q.n,
                certain=q.n-(yes^maybe).bit_count(),lower=yes,upper=maybe)


def summarize(rows):
    out={}
    for arm in next(iter(rows.values()))['forecasts']:
        vals=[r['forecasts'][arm] for r in rows.values()]
        out[arm]={k:sum(r[k] for r in vals) for k in
                  ('axes_fixed','one','complete','certain','n','exact','wrong')}
        out[arm]['without_graph']=sum(r['complete'] and not r['exact'] for r in vals)
        out[arm]['without_rule']=sum(r['complete'] and not r['one'] for r in vals)
    def wins(a):
        return {k for k,r in rows.items() if r['forecasts'][a]['complete']}
    out['active_vs_passive']=paired(wins('active'),wins('passive'))
    out['active_vs_dense']=paired(wins('active'),wins('dense'))
    out['passive_vs_cross']=paired(wins('passive'),wins('cross'))
    return out


def synthetic():
    rows={}
    for key,dirs,name,samples,skips in tasks():
        pool=[Board(x) for x,_,_ in samples[:-1]]
        res=learn(pool,lambda k:samples[k][1])
        q=Board(samples[-1][0])
        pred={arm:dict(taken=ids,**measure(bands,q)) for arm,(ids,bands) in res.items()}
        # The verifier, and only the verifier, now accesses the held-out rule and answer.
        truth=q.label(samples[-1][1])
        choice=sum(1<<AXES.index(t) for t in dirs)
        for arm,(_,bands) in res.items():
            if not any(PREDICATES[t.predicate]==name and not (t.lo & ~choice or choice & ~t.hi)
                       for t in bands):raise ValueError(('excluded hidden model',key,arm))
            p=pred[arm]
            p['wrong']=(p['lower'] & ~truth | truth & ~p['upper']).bit_count()
            if p['wrong']:raise ValueError(('unsound deduction',key,arm))
        rows[key]=dict(axes=dirs,predicate=name,forecasts=pred,discarded=sum(r[2] for r in samples),
                       redraws=skips,signature=digest(samples))
    return dict(cases=rows,report=summarize(rows),discarded=sum(r['discarded'] for r in rows.values()),
                redraws=sum(r['redraws'] for r in rows.values()))


def natural(row):
    examples=[]
    for demo in row['demos']:
        b=Board(demo['input'])
        try:mask=b.label(demo['output'])
        except ValueError as e:return dict(skip=str(e))
        examples.append((b,mask))
    if not any(y for b,y in examples) or not any(b.all^y for b,y in examples):
        return dict(skip='no_contrast')
    bands=infer(examples)
    if not bands:return dict(skip='inconsistent')
    q=Board(row['query'])
    if not q.n:return dict(skip='empty_query')
    return measure(bands,q)


def audit(source,labels):
    prompts=read(source)
    preds={k:natural(r) for k,r in prompts.items()}
    seal=digest(preds)
    gold=read(labels)
    counts=Counter()
    for k,p in preds.items():
        if 'skip' in p:
            counts[p['skip']]+=1
            continue
        counts['eligible']+=1
        counts['complete']+=p['complete']
        q=Board(prompts[k]['query'])
        y=gold[k]
        if len(y)!=q.h or any(len(row)!=q.w for row in y):
            counts['wrong_shape']+=1
            p['incompatible']='dimensions'
            continue
        truth=sum(1<<j for j,(r,c) in enumerate(q.pos) if y[r][c]!=q.value[j])
        p['wrong']=(p['lower'] & ~truth | truth & ~p['upper']).bit_count()
        p['zero_edits']=sum(int(x==0 and z!=0) for a,b in zip(q.grid,y) for x,z in zip(a,b))
        counts['contradicted']+=int(bool(p['wrong']+p['zero_edits']))
        counts['zero_violations']+=int(bool(p['zero_edits']))
        counts['correct_mask']+=int(p['complete'] and not (p['wrong'] or p['zero_edits']))
        for t in ('certain','wrong','n'):counts[t]+=p[t]
    return dict(report=dict(counts),predictions=seal,cases=preds)


if __name__=='__main__':
    mode=sys.argv[1]
    if mode=='lab':data=synthetic()
    elif mode=='natural':data=audit(*sys.argv[3:])
    else:raise ValueError(mode)
    write(sys.argv[2],data)
    print(len(data['cases']),data['report'],data.get('discarded'),data.get('redraws'))
