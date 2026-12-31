"""F1. Probe actual actions at a common prefix, then measure on untouched positions."""
from pathlib import Path
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from collections import Counter
from statistics import mean
import argparse
from scenes import decisions,panel,DEV,TAP
from explain import experiment,BUDGETS,ARMS
from common import seal,unseal,put,read,signs,check_code,seed


def case(args,name):
    bundle={}
    for d in decisions(args,name):
        choices,hold=panel(d)
        assert not set(choices)&set(hold)
        actions=experiment(d.x,choices,hold,d.query,seed(name,d.marker))
        if any(a in d.cache for a in hold):raise ValueError('test position leaked')
        repeated=next(iter(d.cache))
        if d.issue(repeated)!=d.cache[repeated]:raise ValueError('nondeterministic feedback '+name)
        logical=sum(len(t['ids']) for t in actions.values())
        bundle[str(d.marker)]=dict(prefix=d.prefix,state=d.state,null=d.null,pool=choices,test=hold,
                                   n=len(d.cache),logical=logical,arms=actions)
    seal(args.out/(name+'.pred.json'),bundle)
    return name,len(bundle)


def reveal(args,name):
    pred=unseal(args.out/(name+'.pred.json'))
    gold={}
    for d in decisions(args,name):
        j=str(d.marker)
        choices,hold=panel(d)
        if d.state!=pred[j]['state'] or list(map(list,hold))!=pred[j]['test']:raise ValueError('changed state')
        gold[j]=[d.query(a) for a in hold]
        if d.issue(hold[-1])!=d.cache[hold[-1]]:raise ValueError('nondeterministic test '+name)
    if set(gold)!=set(pred):raise ValueError('decision mismatch')
    put(args.out/(name+'.truth.json'),gold)
    return name,len(gold)


def grade(guess,gold,null):
    counts=Counter(gold)
    dominant=counts.most_common(1)[0][0]
    def fraction(ids):
        return mean(float(guess[i]==gold[i]) for i in ids) if ids else None
    return dict(accuracy=fraction(list(range(len(gold)))),
                changed=fraction([i for i,v in enumerate(gold) if v!=null]),
                tail=fraction([i for i,v in enumerate(gold) if v!=dominant]),
                balanced=mean(fraction([i for i,z in enumerate(gold) if z==v]) for v in counts))


def combine(rows):
    return {k:mean(g) if (g:=[r[k] for r in rows if r[k] is not None]) else None for k in rows[0]}


def unit(d,g,b):
    rows={}
    n=len(g)
    for arm,trial in d['arms'].items():
        seen=set(trial['outcomes'][:b])
        t=trial['predictions'][str(b)]
        if not set(t['main'])<=seen or not set(t['frozen'])<=seen:raise ValueError('nonexemplar')
        vals=grade(t['main'],g,d['null'])
        vals.update(reachable=sum(z in seen for z in g)/n,kinds=len(seen),
                    static=grade(t['frozen'],g,d['null'])['accuracy'],
                    popular=g.count(t['mode'])/n)
        rows[arm]=vals
    rows['random']=combine([v for k,v in rows.items() if k.startswith('random')])
    return rows


def analysis(out,names):
    from collections import defaultdict
    table={}
    scores={}
    for name in names:
        d=unseal(out/(name+'.pred.json'))
        gold=read(out/(name+'.truth.json'))
        table[name]={}
        for j,r in d.items():
            g=gold[j]
            table[name][j]=dict(distinct=len(set(g)),n=len(g),nontrivial=sum(y!=r['null'] for y in g),
                identity=g.count(r['null'])/len(g),mode=max(Counter(g).values())/len(g),
                results={str(b):unit(r,g,b) for b in BUDGETS})
        scores[name]={str(b):{arm:combine([r['results'][str(b)][arm] for r in table[name].values()])
                             for arm in (*ARMS,'random')} for b in BUDGETS}
    summary={}
    for b in map(str,BUDGETS):
        s={a:combine([v[b][a] for v in scores.values()]) for a in (*ARMS,'random')}
        def compare(other,field='accuracy',base='active'):
            return signs([r[b][base][field]-r[b][other][field] for r in scores.values()
                          if r[b][base][field]!=None])
        contrasts={a:compare(a) for a in ('random','cover','order','spread','visual','disagree','mass','blind')}
        contrasts.update(tail=compare('random','tail'),balanced=compare('random','balanced'),
                         changed=compare('random','changed'),
                         opening=signs([v['0']['results'][b]['active']['accuracy']-
                                        v['0']['results'][b]['random']['accuracy'] for v in table.values()]),
                         update=signs([v[b]['active']['accuracy']-v[b]['active']['static'] for v in scores.values()]))
        delta=[r[b]['active']['accuracy']-r[b]['random']['accuracy'] for r in scores.values()]
        summary[b]=dict(arms=s,comparisons=contrasts,drop_best=mean(sorted(delta)[:-1]))
    return dict(units=table,games=scores,summary=summary)


def run(args):
    if args.stage!='dev':check_code('f1')
    names=DEV[:2] if args.stage=='dev' else TAP
    args.out.mkdir(exist_ok=True,parents=True)
    with ProcessPoolExecutor(max_workers=args.jobs) as workers:
        if args.stage!='score':
            for result in workers.map(partial(case,args),names):print(result,flush=True)
        if args.stage=='predict':return
        for result in workers.map(partial(reveal,args),names):print('tested',result,flush=True)
    data=analysis(args.out,names)
    put(args.out/'scores.json',data)
    for b,v in data['summary'].items():
        print(b,{a:round(v['arms'][a]['accuracy'],4) for a in ('active','cover','random','spread','disagree','visual')},
              v['comparisons']['random'])


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for key in ('engine','assets','out'):p.add_argument(key,type=Path)
    p.add_argument('stage',choices=['dev','predict','score','both'])
    p.add_argument('--jobs',type=int,default=4)
    run(p.parse_args())
