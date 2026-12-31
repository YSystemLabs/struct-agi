"""F4. A matched test for learned reference frames and actual action contrasts."""
from collections import Counter,defaultdict
from argparse import ArgumentParser
from pathlib import Path
from random import Random
from statistics import mean
import re
import numpy as np
from common import signs,seed,read,put,digest,image_hash,seal,unseal,check_code
from scenes import Session,input_key,PLAY,DEV
from community import Extra,NAMES
from trajectory import choose,choices,slate,capture
from world import Learner,View

POLICIES=('active','visual','rnd')
EXPERTS=('origin','near','click','relative','fixed','nothing','learned')
AUX=tuple(n for n in NAMES if n!='ice_rink_stars')


def create(args,name):
    env=Extra if name in AUX else Session
    return env(args.engine,args.extra if env==Extra else args.assets,name,13)


def prepare(args,name,policy):
    system=Learner()
    path=[]
    rng=Random(seed('fork-train',name,policy))
    s=create(args,name)
    for j in range(24):
        if s.obs[3]!='NOT_FINISHED' or not s.obs[1]:s=create(args,name)
        q=View(s.obs)
        offered=choices(s.obs,Random(seed('fork-menu',name,j)))
        a=choose(policy,offered,system,q,rng,j)
        options=system.candidates(q,a)
        observed=s.step(a)
        path.append(dict(action=a,key=slate(q,a),before=q.id,after=capture((observed[0],*observed[2:]))))
        system.update(q,a,observed,options)
    return system,path


def guarded(model,q,a,record,mode):
    """Matched source-color check and matching color change. Only the reference varies."""
    z=q.x.copy()
    refs=q.origins(a)
    for (code,n),p in record.edits.items():
        if mode!='near':
            bank=model.counts[a[0],code,n]
            if mode=='origin':anchor=-1
            elif mode=='click':anchor=-2 if a[0]==6 else -1
            elif mode=='fixed':
                # Pick a reproducible visible color reference from training, ignoring support.
                candidates=sorted({k for k,f in bank if k>=0})
                anchor=Random(seed('anchor',code,n,a[0])).choice(candidates)
            else:raise ValueError(mode)
            if anchor not in refs:continue
            forms=[(f,u) for (k,f),u in bank.items() if k==anchor]
            if not forms:continue
            # Same tie order as world.template for one reference.
            form=min(forms,key=lambda t:(-t[1],float(np.abs(np.frombuffer(t[0],dtype=np.int8).astype(int)).mean())))[0]
            p=np.frombuffer(form,dtype=np.int8).reshape(-1,2).astype(np.int16)+refs[anchor]
        i,j=p.T
        if i.min()<0 or i.max()>=64 or j.min()<0 or j.max()>=64:continue
        src,dst=divmod(code,16)
        if np.all(q.x[i,j]==src):z[i,j]=dst
    return z,q.level+record.event[0],record.event[1]


def predictions(model,q,a):
    costs=model.proximity(q,a)
    candidates=model.candidates(q,a,costs)
    if not costs:return {k:candidates['nothing'] for k in EXPERTS}
    old=model.past[a[0]][int(np.argmin(costs))]
    out={m:guarded(model,q,a,old,m) for m in ('origin','near','click','fixed')}
    out.update(relative=candidates['relative'],nothing=candidates['nothing'],
               learned=model.select(candidates,a[0])[1])
    return out


def contrast(x,y):
    # Ordered unequal color pairs, with 0 reserved as the common symbol.
    return image_hash(np.where(x!=y,16*x.astype(np.uint16)+y.astype(np.uint16),0))


def ticket(a,b):
    return dict(frames=[capture(a),capture(b)],delta=contrast(a[0],b[0]))


def plan(args,name,models,seen,images):
    env=create(args,name)
    slots=[]
    path=[]
    actual=[]
    rng=Random(seed('paired-test',name))
    for i in range(24):
        if env.obs[3]!='NOT_FINISHED' or not env.obs[1]:break
        q=View(env.obs)
        possible=choices(env.obs,Random(seed('paired-menu',name,i)))
        a=choose('rnd',possible,None,q,rng,i)
        active=(i%3==0 and len(possible)>1)
        if active:
            b=rng.choice([u for u in possible if u!=a])
            forecasts={}
            for policy,learner in models.items():
                p=predictions(learner,q,a)
                r=predictions(learner,q,b)
                forecasts[policy]={k:ticket(p[k],r[k]) for k in EXPERTS}
            slots.append(dict(prefix=list(path),state=input_key(env.obs),a=a,b=b,
                              new_screen=q.id not in images,novel=slate(q,a) not in seen and slate(q,b) not in seen,
                              forecasts=forecasts))
        y=env.step(a)
        if active:actual.append(capture((y[0],y[2],y[3])))
        path.append(a)
    return slots,actual


def fork_answer(args,name,slot):
    records=[]
    for cmd in (slot['a'],slot['b']):
        env=create(args,name)
        for v in slot['prefix']:env.step(v)
        if input_key(env.obs)!=slot['state']:raise ValueError('replay mismatch '+name)
        out=env.step(cmd)
        records.append((out[0],out[2],out[3]))
    h=ticket(*records)
    h['diff']=int(np.count_nonzero(records[0][0]!=records[1][0]))
    return h


def game(args,name,out):
    models={};history={}
    for policy in POLICIES:models[policy],history[policy]=prepare(args,name,policy)
    seen={v['key'] for seq in history.values() for v in seq}
    images={v['before'] for seq in history.values() for v in seq}
    slots,logged=plan(args,name,models,seen,images)
    if not slots:raise ValueError('no two legal alternatives '+name)
    seal(out/(name+'.pred.json'),dict(steps=slots,history=history))
    truth=[]
    for j,r in enumerate(slots):
        pair=fork_answer(args,name,r)
        if pair['frames'][0]!=logged[j]:raise ValueError('A mismatch '+name)
        truth.append(pair)
    put(out/(name+'.truth.json'),truth)
    return len(slots)


def index(args,name):
    dest=args.out
    if args.stage!='dev':check_code('f4')
    dest.mkdir(exist_ok=True,parents=True)
    n=game(args,name,dest)
    print(name,n,flush=True)


def family(name):
    return name[:2] if re.fullmatch('[a-z]{2}[0-9]{2}',name) else name


def game_rates(out,name):
    log=unseal(out/(name+'.pred.json'))
    y=read(out/(name+'.truth.json'))
    rows=list(zip(log['steps'],y,strict=True))
    result={}
    for mode in ('all','novel','new_screen','different','novel_diff','new_diff'):
        def accept(t,z):
            if mode.startswith('novel') and not t['novel']:return False
            if mode.startswith('new') and not t['new_screen']:return False
            return bool(z['diff']) if 'diff' in mode else True
        sub=[(t,z) for t,z in rows if accept(t,z)]
        if not sub:continue
        table={}
        for policy in POLICIES:
            for arm in EXPERTS:
                pairs=[(t['forecasts'][policy][arm],z) for t,z in sub]
                key=policy+'/'+arm
                table[key]=dict(frame=mean(float(p['frames'][j]==z['frames'][j]) for p,z in pairs for j in range(2)),
                                pair=mean(float(p['frames']==z['frames']) for p,z in pairs),
                                delta=mean(float(p['delta']==z['delta']) for p,z in pairs))
        result[mode]=dict(n=len(sub),metrics=table)
    return result


def summary(out,names):
    games={key:game_rates(out,key) for key in names}
    reports={}
    for mode in ('all','novel','new_screen','different','novel_diff','new_diff'):
        data={key:t[mode] for key,t in games.items() if mode in t}
        if not data:continue
        scores={k:{f:mean(r['metrics'][k][f] for r in data.values()) for f in ('frame','pair','delta')}
                for k in next(iter(data.values()))['metrics']}
        def contrast_table(a,b):
            result={}
            for f in ('frame','delta'):
                diff={id:r['metrics'][a][f]-r['metrics'][b][f] for id,r in data.items()}
                grouped=defaultdict(list)
                for id,d in diff.items():grouped[family(id)].append(d)
                result[f]=dict(games=signs(list(diff.values())),
                               families=signs([mean(v) for v in grouped.values()]))
            return result
        comps={arm:contrast_table('rnd/relative','rnd/'+arm) for arm in EXPERTS if arm!='relative'}
        comps.update(active=contrast_table('active/learned','rnd/learned'),
                     visual=contrast_table('visual/learned','rnd/learned'))
        reports[mode]=dict(n=len(data),pairs=sum(t['n'] for t in data.values()),
                           rates=scores,comparisons=comps)
    return dict(games=games,summary=reports)


def run(args):
    from concurrent.futures import ProcessPoolExecutor
    from functools import partial
    names={'dev':DEV,'earlier':PLAY,'extra':AUX}[args.stage]
    todo=sorted(names,key=lambda s:(s!='sheep_herder',s))
    if args.stage!='dev':check_code('f4')
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        list(pool.map(partial(index,args),todo))
    result=summary(args.out,names)
    put(args.out/'scores.json',result)
    for m in ('all','different'):
        r=result['summary'].get(m)
        if r:print(m,r['n'],r['pairs'],r['comparisons']['origin'])


if __name__=='__main__':
    p=ArgumentParser()
    for k in ('engine','assets','extra','out'):p.add_argument(k,type=Path)
    p.add_argument('stage',choices=['dev','earlier','extra'])
    p.add_argument('--jobs',type=int,default=4)
    run(p.parse_args())
