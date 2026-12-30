"""Old-panel object diagnosis, kept separate from D1. No access to task IDs."""
from collections import Counter
from pathlib import Path
from itertools import product
import argparse
import numpy as np
from scipy import ndimage as ndi

from observations import partition
from experiment import predict, unseal
from split import read, dump, digest


def boxes(ids):
    return [(a.start,b.start,a.stop,b.stop) for x in ndi.find_objects(ids)
            if x is not None for a,b in [x]]


def segments(mask):
    return [(q[0].start,q[0].stop) for q in ndi.find_objects(ndi.label(mask)[0])]


def combine(rows,cols):
    return [(r,c,s,d) for (r,s),(c,d) in product(rows,cols)]


def uniform_grid(x, color):
    return combine(segments(~(x==color).all(axis=1)),segments(~(x==color).all(axis=0)))


def tile(x, nr, nc):
    h,w=x.shape
    if h%nr or w%nc:
        return []
    return [(r,c,r+h//nr,c+w//nc) for r in range(0,h,h//nr) for c in range(0,w,w//nc)]


def period(x):
    # Smallest offset preserving equality on the common domain.
    return next((i for i in range(1,len(x)) if np.array_equal(x[i:],x[:-i])),len(x))


def views(x):
    h,w=x.shape
    counts=np.bincount(x.ravel(),minlength=10)
    freq=[int(i) for i in np.argsort(-counts,kind='stable') if counts[i]]
    bg=freq[0]
    legacy=[bg,freq[min(1,len(freq)-1)],0]
    yield 'period',[(0,0,period(x),period(x.T))]
    for i,v in enumerate(legacy):
        yield 'cc4.'+str(i),boxes(partition(x,'ink','4',v))
    groups={
        'cc8':boxes(partition(x,'ink','8',bg)),
        'same4':boxes(partition(x,'color','4',bg)),
        'same8':boxes(partition(x,'color','8',bg)),
        'equal':boxes(partition(x,'color','any',bg)),
    }
    for code,bs in groups.items():
        yield code,bs
    for rank,v in enumerate(legacy):
        yield 'split.'+str(rank),uniform_grid(x,v)
    if max(h,w)%min(h,w)==0 and h!=w:
        yield 'square',tile(x,h//min(h,w),w//min(h,w))
    for a,b in product(range(1,5),repeat=2):
        if a*b>1:
            yield 'tile.%d.%d'%(a,b),tile(x,a,b)
    for code,bs in groups.items():
        for shift in [1,-1]:
            yield code+'.margin'+str(shift),[(r-shift,c-shift,s+shift,d+shift)
                                             for r,c,s,d in bs]
    for v in legacy:
        coords=np.argwhere(x!=v)
        if not len(coords):
            continue
        r,c=coords.min(0)
        s,d=coords.max(0)+1
        i=legacy.index(v)
        for a,b in [(1,1),(2,2),(1,2),(2,1)]:
            sub=tile(x[r:s,c:d],a,b)
            yield 'foreground.%d.%d.%d'%(i,a,b),[(u+r,f+c,g+r,j+c) for u,f,g,j in sub]
    # Boundary-relative cells after centering or removing the same number of layers.
    for i in range(1,4):
        yield 'trim.'+str(i),[(i,i,h-i,w-i)]


def symmetries(z):
    return (np.array_equal(z,z[::-1]),np.array_equal(z,z[:,::-1]),
            np.array_equal(z,z[::-1,::-1]),np.array_equal(z,z.T))


def describe(x,bs):
    parts=[x[r:s,c:d] for r,c,s,d in bs]
    words=[(p.shape,p.tobytes()) for p in parts]
    same=Counter(words)
    freq=Counter(x.ravel())
    bg=min(freq,key=lambda v:(-freq[v],v))
    records=[]
    for (r,c,s,d),p,k in zip(bs,parts,words):
        pal=Counter(p.ravel())
        source=min(pal,key=lambda v:(-pal[v],v))
        hor,vert,turn,diag=symmetries(p)
        frame=np.concatenate([p[0],p[-1],p[:,0],p[:,-1]])
        vals=dict(copies=same[k],colors=len(pal),area=p.size,
                  ink=p.size-pal[bg],minority=p.size-pal[source],
                  symmetry=int(hor)+int(vert)+int(turn),turn=turn,vert=vert,hor=hor,diag=diag,
                  frame=len(np.unique(frame)),global_count=freq[source],
                  most=max(pal.values()),least=min(pal.values()),height=s-r,width=d-c,
                  largest=max(freq[v] for v in pal),rarest=min(freq[v] for v in pal),
                  square=(s-r==d-c),top=r,left=c,
                  margin=min(r,c,len(x)-s,x.shape[1]-d))
        records.append((digest(p.tolist()),vals))
    return records


def compile_grid(grid):
    x=np.asarray(grid,dtype=int)
    h,w=x.shape
    answers, candidates, memo = {},{},{}
    total=0
    for rule,boxes_ in views(x):
        bs=tuple(dict.fromkeys(tuple(map(int,b)) for b in boxes_
                              if 0<=b[0]<b[2]<=h and 0<=b[1]<b[3]<=w and tuple(b)!=(0,0,h,w)))
        if not bs or len(bs)>128:
            continue
        if bs not in memo:
            memo[bs]=describe(x,bs)
        rec=memo[bs]
        total+=len(bs)
        candidates[rule]=sorted(set(v for v,z in rec))
        if len(candidates[rule])==1:
            answers[rule+'/unique']=candidates[rule][0]
        for key in rec[0][1]:
            for direction,op in [('max',max),('min',min)]:
                best=op(d[key] for _,d in rec)
                objs={v for v,d in rec if d[key]==best}
                if len(objs)==1:
                    answers[rule+'/'+direction+'.'+key]=next(iter(objs))
    return answers,candidates,total


def infer(prompt):
    if set(prompt)!={'demos','query'}:
        raise ValueError("unexpected metadata")
    demos=prompt['demos']
    grids=[p['input'] for p in demos]+[prompt['query']]
    compiled=[compile_grid(g) for g in grids]
    ps,regions,ns=zip(*compiled)
    labels=[digest(p['output']) for p in demos]
    order=list(dict.fromkeys(k for c in regions for k in c))
    def program_cost(rule):
        tag,feature=rule.split('/')
        f=feature.split('.')[-1]
        pos=order.index(tag)
        family_cost=0 if tag=='period' else 1 if pos<12 else 2 if pos<28 else 3
        complexity=(0 if f=='unique' else 5 if f in ('top','left') else 2)
        return (family_cost+complexity,pos)
    fits=[k for k in ps[0] if all(d.get(k)==y for d,y in zip(ps,labels))]
    possible=sorted([k for k in fits if k in ps[-1]],key=program_cost)
    selected=possible[0] if possible else None
    baseline=next((v for v in possible if v.startswith('cc4.')),None)
    return dict(pred=ps[-1][selected] if selected else None,program=selected,
                aligned_pred=ps[-1][baseline] if baseline else None,aligned_program=baseline,
                valid_demos=len(fits), executable=len(possible),
                answers=len({ps[-1][k] for k in possible}),
                available=sorted({ps[-1][k] for k in possible}),regions=regions,draws=ns)


def score(stem,prompts,labels):
    data=unseal(stem)
    bank=read(prompts)
    assert data['prompts']==digest(bank)
    labels=read(labels)
    report={}
    for k,row in data['rows'].items():
        gold=[digest(d['output']) for d in bank[k]['demos']]+[digest(labels[k])]
        choices=[{name for name,boxes in r.items() if y in boxes}
                 for r,y in zip(row['regions'],gold,strict=True)]
        consistent=set.intersection(*choices)
        report[k]=dict(hit=row['pred']==gold[-1],program=row['program'],
                       aligned_hit=row['aligned_pred']==gold[-1],aligned_program=row['aligned_program'],
                       fixed_draws=sum(len(c) for img in row['regions']
                                       for method,c in img.items() if method.startswith('cc4.')),
                       proposals=sum(row['draws']),covered=all(choices),
                       legacy=all(any(u.startswith('cc4.') for u in s) for s in choices),
                       common=sorted(consistent),reachable=gold[-1] in row['available'],
                       abstain=row['pred'] is None,alternatives=row['answers'])
    summary={m:sum(bool(row[m]) for row in report.values())
             for m in ['legacy','aligned_hit','covered','common','reachable','hit','abstain']}
    return dict(summary=summary,cases=report)


def run(data_dir,out, jobs=4):
    prompts=data_dir/'crop.json'
    predict(prompts,out/'crop',jobs,infer)
    report=score(out/'crop',prompts,data_dir/'crop.labels.json')
    dump(out/'crop-score.json',report)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('data_dir',type=Path)
    p.add_argument('out',type=Path)
    args=p.parse_args()
    res=run(args.data_dir,args.out)
    print(res['summary'])
    for k,v in res['cases'].items():
        print(k,'+' if v['hit'] else '-',v['covered'],v['reachable'],v['program'],v['alternatives'])
