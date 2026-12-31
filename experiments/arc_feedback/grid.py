"""Choose which real train output to request. Fixed, unmodified G3 solver."""
from argparse import ArgumentParser
from collections import Counter,defaultdict
from concurrent.futures import ProcessPoolExecutor
from statistics import mean
from pathlib import Path
import json,sys
from itertools import combinations
import numpy as np
from scipy.spatial.distance import pdist

from common import HERE,check_code,read,put,seal,unseal,digest,signs
sys.path.append(str(HERE.parent/'arc_growth'))
sys.path.append(str(HERE.parent/'arc_distinctions'))
from relation import Lattice,RADIUS
from program import Task,execute,environment,DEFAULT
from panels import training
from split import prepare


def load_extra(root):
    manifest=read(HERE/'grid-sources.json')
    def subset(tag,base):
        file=base/(tag+'.jsonl')
        if file.exists():
            obj=dict(json.loads(s) for s in file.read_text().splitlines())
        else:
            obj={name:read(base/name)['train'] for name in manifest[tag]['files']}
        if set(obj)!=set(manifest[tag]['files']):raise ValueError(tag+' paths changed')
        return obj
    return subset('concept',root.concept),subset('tama',root.external)


def build(args):
    arc=training(args.arc2,'arc')
    old=training(args.old_concept,'concept')
    legacy=training(args.old_external,'external')
    c,t=load_extra(args)
    if not list(map(len,(arc,old,legacy,c,t)))==[1000,64,202,96,200]:raise ValueError('coverage')
    refs=read(HERE/'prior-inputs.json')
    for k,v in [('arc',arc),('old',old),('legacy',legacy)]:
        if digest(v)!=refs[k]:raise ValueError('previous data differs '+k)
    counts=Counter(digest(pair['input']) for data in [arc,old,legacy,c,t]
                   for task in data.values() for pair in task)
    split=args.out/'partitions'
    prepare(args.arc2,split)
    old_x,old_y=read(split/'confirm.json'),read(split/'confirm.labels.json')
    samples={}
    info={}
    for tag,bank in [('arc2',{k:arc[k] for k in old_x}),('concept',c),('tama',t)]:
        prompts={};gold={};groups={}
        excluded=Counter()
        for k,row in sorted(bank.items()):
            if len(row)<3:
                excluded['few']+=1
                continue
            *demos,q=row
            if any(np.shape(u['input'])!=np.shape(u['output']) for u in demos):
                excluded['size']+=1
                continue
            if tag!='arc2' and counts[digest(q['input'])]>1:
                excluded['overlap']+=1
                continue
            x=dict(demos=[dict(input=r['input'],output=r['output']) for r in demos],query=q['input'])
            if tag=='arc2':
                assert old_x[k]==x and old_y[k]==q['output']
            groups[k]=k if tag=='arc2' else k.split('/')[-2]
            prompts[k]=x
            gold[k]=q['output']
        samples[tag]=prompts
        info[tag]=dict(groups=groups,omitted=dict(excluded),n=len(prompts),x=digest(prompts),y=digest(gold))
        put(split/(tag+'.gold.json'),gold)
    return samples,info


def signature(grid):
    z=Lattice([grid])
    fields=[t.data for t in z.base() if t.copy]
    for i in range(4):
        fields.extend(t.data for t in z.axis(i) if t.copy)
    return pdist(np.stack(fields),metric='hamming')


def initial(candidates,query):
    support=set(np.ravel(query))
    needed=signature(query)
    areas=list(map(np.size,candidates))
    diversity=[len(np.unique(x)) for x in candidates]
    utility=[]
    for x,size in zip(candidates,areas):
        available=signature(x)
        # Reward distinctions needed for this query that a demonstration can reveal.
        can=np.minimum(needed,available).sum()/(1e-9+needed.sum())
        color=len(support.intersection(np.ravel(x)))/len(support)
        utility.append(float(can+.12*color+.04*size/max(areas)))
    return dict(contrast=int(np.argmax(utility)),largest=int(np.argmax(areas)),
                palette=int(np.argmax(diversity)),first=0),utility


def guided(demos,q):
    row=Task(dict(demos=demos,query=q)).infer('guided')
    return digest(row['answers'][0]['grid'] if row['answers'] else None)


def question(demo,candidates,query):
    """Use disagreements that induce distinct unseen-query predictions, before labels arrive."""
    solver=Task(dict(demos=[demo],query=query))
    views=[]
    primary=None
    lattice=Lattice(candidates)
    for policy in DEFAULT:
        fit=solver.infer(policy)
        if not fit['answers']:continue
        env=environment(lattice,fit['pairs'])
        for option in fit['answers']:
            answer=digest(option['grid'])
            values=execute(option['program'],env).astype(np.int32)
            split=np.split(values,np.cumsum([np.size(v) for v in candidates])[:-1])
            if policy=='guided' and primary is None:
                primary=[digest(v.reshape(np.shape(c)).tolist()) for c,v in zip(candidates,split)]
            views.append((answer,split))
    pairs=[(x,y) for (a,x),(b,y) in combinations(views,2) if a!=b]
    evals=[]
    for i,v in enumerate(candidates):
        diff=sum(not np.array_equal(x[i],y[i]) for x,y in pairs)
        counts=sum(int(np.count_nonzero(x[i]!=y[i])) for x,y in pairs)
        evals.append((diff,counts))
    choice=max(range(len(candidates)),key=lambda i:evals[i])
    return dict(contrast=choice,first=0,largest=int(np.argmax(list(map(np.size,candidates))))),primary,evals


def forecast(row):
    demos,q=row['demos'],row['query']
    x=[d['input'] for d in demos]
    rules,scores=initial(x,q)
    if len(x)>2:q2,check,disagree=question(demos[0],x[1:],q)
    # Policy indices frozen. Refit each possible choice independently to compute random expectation.
    predictions=[guided([d],q) for d in demos]
    entry=dict(one=dict(choices=rules,pred=predictions,merit=scores),all=guided(demos,q))
    if len(x)>2:
        refit=[guided([demos[0],d],q) for d in demos[1:]]
        stable=[check is not None and check[j]==digest(d['output']) for j,d in enumerate(demos[1:])]
        entry['two']=dict(choices=q2,pred=refit,merit=disagree,valid=stable)
    return entry


def evaluate(results,gold,groups):
    out={}
    for kind in ['one','two']:
        rows={}
        for key,r in results.items():
            if kind not in r:continue
            g=digest(gold[key])
            case=r[kind]
            got=[float(h==g) for h in case['pred']]
            vals={k:got[j] for k,j in case['choices'].items()}
            vals.update(all=float(r['all']==g),random=mean(got),oracle=max(got))
            if kind=='two':
                j=case['choices']['contrast']
                vals.update(initial=float(r['one']['pred'][0]==g))
                vals['retain']=vals['initial'] if case['valid'][j] else vals['contrast']
            rows[key]=vals
        if not rows:continue
        def aggregate(items):return {k:mean(r[k] for r in items) for k in items[0]}
        families=defaultdict(list)
        for k,v in rows.items():families[groups[k]].append(v)
        paired={m:signs([r['contrast']-r[m] for r in rows.values()]) for m in ('first','largest','random')}
        out[kind]=dict(n=len(rows),groups=len(families),rates=aggregate(list(rows.values())),
                       equal_family=aggregate([aggregate(a) for a in families.values()]),paired=paired,
                       rows=rows)
    return out


def run(args):
    if RADIUS!=2:raise ValueError('default radius required')
    check_code('f3')
    args.out.mkdir(parents=True,exist_ok=False)
    data,info=build(args)
    ev=args.out/'evidence'
    put(ev/'inventory.json',info)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for name,bank in data.items():
            print(name,len(bank),info[name]['omitted'],flush=True)
            res=dict(zip(bank,pool.map(forecast,bank.values(),chunksize=2),strict=True))
            seal(ev/(name+'.json'),res)
    for name in data:
        labels=read(args.out/'partitions'/(name+'.gold.json'))
        if digest(labels)!=info[name]['y']:raise ValueError('wrong labels')
        scores=evaluate(unseal(ev/(name+'.json')),labels,info[name]['groups'])
        put(ev/(name+'-scores.json'),scores)
        for kind,t in scores.items():
            print(name,kind,t['n'],{k:round(v*t['n'],2) for k,v in t['rates'].items()})


if __name__=='__main__':
    p=ArgumentParser()
    for name in ('arc2','old_concept','old_external','concept','external','out'):
        p.add_argument(name,type=Path)
    p.add_argument('--jobs',type=int,default=4)
    run(p.parse_args())
