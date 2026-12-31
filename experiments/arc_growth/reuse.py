"""A3. Programs learned on other recordings. No update from the target trajectory."""
from collections import defaultdict,Counter
from pathlib import Path
import sys
import json

import numpy as np
from panels import digest,write
from consensus import recordings,observe,effect

OFFSETS=[(k*a,k*b) for k in range(1,7) for a,b in ((0,1),(1,0),(1,1),(1,-1))]
CAPS={'palette':16,'touch':16+2*256,'reach':16+len(OFFSETS)*256}


def facts(x):
    h,w=x.shape
    counts=[np.bincount(x.ravel(),minlength=16)]
    for dy,dx in OFFSETS:
        p=x[:h-dy,max(0,-dx):w-max(0,dx)]
        q=x[dy:,max(0,dx):w-max(0,-dx)]
        unlike=p!=q
        counts.append(np.bincount(16*p[unlike]+q[unlike],minlength=256))
    return np.concatenate(counts).astype(np.int32)


def label(j):
    if j<16:return f'count({j})'
    t,pair=divmod(j-16,256)
    a,b=OFFSETS[t]
    return f'links({a},{b},{pair//16},{pair%16})'


def transitions(path):
    prev=None
    for line in path.read_text().splitlines():
        r=json.loads(line)['data']
        a=r['action_input']
        if a['id']=='RESET':
            prev=observe(r)
            continue
        token=int(a['id'].removeprefix('ACTION'))
        if prev is None or prev[2]!='NOT_FINISHED' or token not in prev[3] or a.get('data'):
            raise ValueError('invalid transition')
        game=r['game_id']
        level=prev[1]
        key=digest([game,level,token,prev[0].tolist()])
        values=facts(prev[0])
        cur=observe(r)
        yield (game,level,token,key,values,digest(effect(prev,cur)))
        prev=cur


def top(seq):
    return Counter(seq).most_common(1)[0][0]


def build(x,y,cols,depth=0):
    winner,freq=Counter(y).most_common(1)[0]
    n=len(y)
    if depth==3 or n<4 or freq>=n-1 or len(cols)==0:return winner
    # Evaluate all thresholds in parallel. A stable sort makes tie-breaking deterministic.
    order=np.argsort(x[:,cols],axis=0,kind='stable')
    values=np.take_along_axis(x[:,cols],order,axis=0)
    classes,encoding=np.unique(y,return_inverse=True)
    ids=encoding[order]
    pre=np.zeros((n-1,len(cols)),dtype=np.int32)
    post=pre.copy()
    for i in range(len(classes)):
        step=np.cumsum(ids==i,axis=0,dtype=np.int32)
        np.maximum(pre,step[:-1],out=pre)
        np.maximum(post,step[-1]-step[:-1],out=post)
    score=np.where(values[1:]!=values[:-1],pre+post,0)
    score[0]=score[-1]=0
    if int(score.max())<freq+2:return winner
    col,pos=map(int,np.unravel_index(np.argmax(score.T),score.T.shape))
    j=int(cols[col])
    v=int(values[pos,col])
    left=x[:,j]<=v
    return [j,label(j),v,build(x[left],y[left],cols,depth+1),
            build(x[~left],y[~left],cols,depth+1)]


def compile_tree(x,y,cap):
    fields=np.flatnonzero(np.ptp(x[:,:cap],axis=0))
    if fields.size:
        _,keep=np.unique(x[:,fields].T,axis=0,return_index=True)
        fields=fields[np.sort(keep)]
    return build(x,y,fields)


def execute(tree,x):
    node=tree
    while isinstance(node,list):
        j,_,v,yes,no=node
        node=yes if x[j]<=v else no
    return str(node)


def train(rows):
    groups=defaultdict(list)
    for _,level,a,key,x,y in rows:groups[level,a].append((x,y))
    models={}
    for k,examples in groups.items():
        x=np.stack([e[0] for e in examples])
        y=np.array([e[1] for e in examples])
        models[k]=(x,y,{arm:compile_tree(x,y,cap) for arm,cap in CAPS.items()})
    fallback={a:top(y for _,_,b,_,_,y in rows if b==a) for a in sorted({r[2] for r in rows})}
    return models,fallback,top(r[-1] for r in rows)


def predict(trained,level,a,v):
    models,back,default=trained
    if (level,a) not in models:
        return {m:back.get(a,default) for m in ('majority','nearest',*CAPS)}
    x,y,trees=models[level,a]
    d=np.abs(x[:,:CAPS['touch']]-v[:CAPS['touch']]).sum(1)
    result={'majority':top(y),'nearest':top(y[d==d.min()])}
    result.update({k:execute(t,v) for k,t in trees.items()})
    return result


def stats(steps):
    scores={}
    for a in ('majority','nearest',*CAPS):
        def right(t,m):return t['answer']==t['forecasts'][m]
        scores[a]=dict(hit=sum(right(t,a) for t in steps),
                       added=sum(right(t,'reach') and not right(t,a) for t in steps),
                       lost=sum(not right(t,'reach') and right(t,a) for t in steps))
    return dict(n=len(steps),unique=len(set(t['key'] for t in steps)),scores=scores)


def summarize(rows):
    steps=[t for r in rows for t in r['steps']]
    new=[t for t in steps if t['novel']]
    seen=set()
    distinct=[]
    for t in new:
        if t['key'] in seen:continue
        seen.add(t['key'])
        distinct.append(t)
    return dict(all=stats(steps),novel=stats(new),first=stats(distinct))


def run(root):
    bank={k:list(transitions(p)) for k,p in recordings(root).items()}
    traces={}
    for k,held in bank.items():
        game=held[0][0]
        train_rows=[r for name,p in bank.items() if name!=k for r in p if r[0]==game]
        seen={r[3] for r in train_rows}
        fitted=train(train_rows)
        seq=[]
        for g,l,a,key,x,y in held:
            if g!=game:raise ValueError('mixed recordings')
            forecast=predict(fitted,l,a,x)
            seq.append(dict(key=key,level=l,action=a,novel=key not in seen,forecasts=forecast,answer=y))
        trees={str(j):m[2] for j,m in fitted[0].items()}
        traces[k]=dict(game=game,steps=seq,trees=trees)
        traces[k]['report']=summarize([traces[k]])
    report={'pooled':summarize(traces.values())}
    for game in sorted({r['game'] for r in traces.values()}):
        report[game]=summarize([r for r in traces.values() if r['game']==game])
    return dict(report=report,traces=traces)


if __name__=='__main__':
    result=run(Path(sys.argv[1]))
    write(sys.argv[2],result)
    print(result['report']['pooled'])
