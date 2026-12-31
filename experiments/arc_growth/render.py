"""A4. Translate learned edits relative to observable anchors. No game-specific branches."""
from collections import Counter,defaultdict
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
import sys,json
import numpy as np

from panels import digest,write
from consensus import observe,effect,recordings
from reuse import facts,compile_tree,execute,top,OFFSETS,CAPS


def frame_hash(x):
    return sha256(x.astype(np.uint8,copy=False).tobytes()).hexdigest()


def anchors(x):
    out={-1:(0,0)}
    for c in np.unique(x):
        rows,cols=np.where(x==c)
        for u,i in enumerate([int(rows.min()),int(rows.max())]):
            for v,j in enumerate([int(cols.min()),int(cols.max())]):
                out[int(c)*4+2*u+v]=(i,j)
    return out


@dataclass
class Input:
    level:int
    action:int
    x:np.ndarray
    key:str
    origins:dict
    values:np.ndarray


@dataclass
class Example:
    inp:Input
    y:np.ndarray
    outcome:tuple
    signature:str
    templates:dict


def encode(x,y,origins):
    rows,cols=np.where(x!=y)
    codes=x[rows,cols]*16+y[rows,cols]
    result={}
    for c in np.unique(codes):
        sel=codes==c
        r,s=rows[sel],cols[sel]
        forms={}
        for i,(a,b) in origins.items():
            forms[i]=(np.stack([r-a,s-b],axis=1)).astype(np.int8).tobytes()
        result[int(c),len(r)]=forms
    return result


def load(path):
    seq=[]
    game=prev=None
    for line in path.read_text().splitlines():
        rec=json.loads(line)['data']
        if game is None:game=rec['game_id']
        if game!=rec['game_id']:raise ValueError('mixed games')
        a=rec['action_input']
        if a['id']=='RESET':
            prev=observe(rec)
            continue
        token=int(a['id'].removeprefix('ACTION'))
        if prev is None or prev[2]!='NOT_FINISHED' or token not in prev[3] or a.get('data'):
            raise ValueError('invalid transition')
        x=prev[0]
        key=digest([game,prev[1],token,x.tolist()])
        item=Input(prev[1],token,x,key,anchors(x),facts(x))
        cur=observe(rec)
        y=effect(prev,cur)
        seq.append(Example(item,cur[0],y,digest(y),encode(x,cur[0],item.origins)))
        prev=cur
    return game,seq


def templates(rows):
    counter=defaultdict(Counter)
    for ex in rows:
        for k,forms in ex.templates.items():counter[k].update(forms.items())
    # Prefer the absolute origin when support is tied, then color and corner order.
    return {k:sorted(c.items(),key=lambda p:(-p[1],p[0])) for k,c in counter.items()}


def apply(x,origins,bank,changes,relative=True):
    out=x.copy()
    done=np.zeros_like(x,dtype=np.int8)
    applied=[]
    for c,n in changes:
        src,dst=divmod(c,16)
        for (i,mask),support in bank.get((c,n),[]):
            if (i!=-1 and not relative) or i not in origins:continue
            a,b=origins[i]
            r,s=np.frombuffer(mask,dtype=np.int8).reshape(-1,2).T
            r,s=r.astype(int)+a,s.astype(int)+b
            if min(r.min(),s.min())<0 or r.max()>=x.shape[0] or s.max()>=x.shape[1]:continue
            if not np.all(x[r,s]==src):continue
            out[r,s]=dst
            done[r,s]+=1
            applied.append([c,n,i,support])
            break
    conflict=done>1
    out[conflict]=x[conflict]
    return out,applied


def compile_models(rows):
    x=np.stack([v.inp.values for v in rows])
    y=np.array([v.signature for v in rows])
    axial=list(range(16))
    for j,(a,b) in enumerate(OFFSETS):
        if not a or not b:axial.extend(range(16+j*256,16+(j+1)*256))
    rules={k:compile_tree(x,y,cap) for k,cap in
           [('touch',CAPS['touch']),('diag',16+4*256),('reach',CAPS['reach'])]}
    rules['axial']=compile_tree(x[:,axial],y,len(axial))
    return rules,axial,top(y),{r.signature:r.outcome for r in rows},templates(rows),rows


def forecast(model,q):
    rules,axial,mode,decode,bank,rows=model
    signals={k:execute(tree,q.values[axial] if k=='axial' else q.values) for k,tree in rules.items()}
    signals.update(absolute=signals['reach'],majority=mode)
    current=q.x
    nearest=min(rows,key=lambda r:int(np.count_nonzero(r.inp.x!=current)))
    copy=current.copy()
    good=(nearest.inp.x!=nearest.y)&(nearest.inp.x==current)
    copy[good]=nearest.y[good]
    guesses={'identity':(current,(0,'NOT_FINISHED',())), 'neighbor':(copy,nearest.outcome)}
    used=[]
    for k,sig in signals.items():
        event=decode[sig]
        predicted,info=apply(current,q.origins,bank,event[2],k!='absolute')
        guesses[k]=predicted,event
        if k=='reach':used=info
    return guesses,used


def evaluate(guesses,ex):
    y=ex.y
    return {k:dict(frame=frame_hash(z),effect=digest(event),errors=int(np.count_nonzero(y!=z)),
                   joint=bool(np.array_equal(y,z) and event[:2]==ex.outcome[:2]))
            for k,(z,event) in guesses.items()}


def score(rows):
    if not rows:return dict(n=0,arms={})
    def hit(s,m):
        return s['forecasts'][m]['errors']==0
    arms={}
    for k in rows[0]['forecasts']:
        arms[k]=dict(frame=sum(hit(r,k) for r in rows),
                     summary=sum(r['answer']==r['forecasts'][k]['effect'] for r in rows),
                     joint=sum(r['forecasts'][k]['joint'] for r in rows),
                     gains=sum(hit(r,'reach') and not hit(r,k) for r in rows),
                     losses=sum(hit(r,k) and not hit(r,'reach') for r in rows))
    return dict(n=len(rows),arms=arms)


def describe(rows):
    fresh=[r for r in rows if r['novel']]
    initial={}
    for r in fresh:initial.setdefault(r['key'],r)
    return dict(all=score(rows),novel=score(fresh),first=score(list(initial.values())),
                familiar=score([r for r in fresh if r['level_seen']]),
                new_level=score([r for r in fresh if not r['level_seen']]))


def holdout(train,held):
    seen={r.inp.key for r in train}
    levels={r.inp.level for r in train}
    by_key=defaultdict(list)
    for r in train:
        by_key[r.inp.level,r.inp.action].append(r)
        by_key[None,r.inp.action].append(r)
        by_key[None,None].append(r)
    models={}
    steps=[]
    for ex in held:
        q=ex.inp
        key=next(k for k in [(q.level,q.action),(None,q.action),(None,None)] if k in by_key)
        if key not in models:models[key]=compile_models(by_key[key])
        guesses,info=forecast(models[key],q)
        steps.append(dict(key=q.key,novel=q.key not in seen,level_seen=q.level in levels,
                          level=q.level,action=q.action,used=info,
                          target=frame_hash(ex.y),answer=ex.signature,forecasts=evaluate(guesses,ex)))
    return dict(steps=steps,report=describe(steps))


def run(root):
    paths=recordings(root)
    source={k:load(p) for k,p in paths.items()}
    results={}
    for k,(game,held) in source.items():
        train=[v for i,(g,rows) in source.items() if i!=k and game==g for v in rows]
        results[k]=dict(game=game,**holdout(train,held))
    report={'pooled':describe([s for r in results.values() for s in r['steps']])}
    for game in sorted(set(r['game'] for r in results.values())):
        report[game]=describe([s for r in results.values() if r['game']==game for s in r['steps']])
    from consensus import D1
    manifest=json.loads((D1/'traces.json').read_text())['recordings']
    def batch(prefix):
        ids={r['sha256'] for r in manifest if prefix in r['path']}
        assert len(ids)==4
        return [v for k,(_,rows) in source.items() if k in ids for v in rows]
    chrono=holdout(batch('ls20-early'),batch('ls20-sweep'))
    return dict(report=report,traces=results,chronological=chrono)


if __name__=='__main__':
    res=run(Path(sys.argv[1]))
    write(sys.argv[2],res)
    for group,r in res['report'].items():print(group,r['novel'])
    print('early to sweep',[(k,t['n'],t['arms'].get('reach')) for k,t in res['chronological']['report'].items()])
