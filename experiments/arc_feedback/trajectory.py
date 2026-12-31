"""F2. Train on a single, policy-dependent action stream. Predict on common fresh streams."""
from argparse import ArgumentParser
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from functools import partial
from pathlib import Path
from random import Random
from statistics import mean
import numpy as np
from common import check_code,digest,seal,unseal,put,read,seed,image_hash,signs
from scenes import DEV,PLAY,Session,clicks,input_key
from world import Learner,View,EXPERTS

POLICIES=('active','visual','cycle','quota','rnd1','rnd2','rnd3','rnd4')
STEPS=24


def choices(obs,rng):
    x,ids,_,_=obs
    out=[(i,-1,-1) for i in ids if i!=6]
    if 6 in ids:out+=clicks(x,rng,12)
    rng.shuffle(out)
    return out


def choose(policy,options,model,q,rng,j):
    keys=[a for a in options if a[0]!=6]
    points=[a for a in options if a[0]==6]
    if policy.startswith('rnd'):
        take=points and (not keys or rng.random()<.5)
        return rng.choice(points if take else keys)
    if policy=='cycle':
        token=q.actions[j%len(q.actions)]
        return next(a for a in options if a[0]==token)
    if policy=='quota':
        if keys and points:options=points if model.examples[6] < (j+1)*.5 else keys
        return max(options,key=lambda a:model.proposal(q,a,True))
    return max(options,key=lambda a:model.proposal(q,a,policy=='active'))


def slate(view,action):
    return digest([view.id,view.level,view.status,view.actions,action])


def capture(pred):
    z,l,s=pred
    return digest([image_hash(z),l,s])


def stream(args,name,group):
    game=None
    episode=-1
    for i in range(STEPS):
        if game is None or game.obs[3]!='NOT_FINISHED' or not game.obs[1]:
            episode+=1
            game=Session(args.engine,args.assets,name,seed('start',name,group,episode))
        q=View(game.obs)
        pool=choices(game.obs,Random(seed('menu',name,group,i)))
        yield i,episode,game,q,pool


def practice(args,name,policy):
    model=Learner()
    brief=[]
    rng=Random(seed('explore',name,policy))
    for i,ep,game,q,options in stream(args,name,'training'):
        a=choose(policy,options,model,q,rng,i)
        options=model.candidates(q,a)
        pick,pred=model.select(options,a[0])
        actual=game.step(a)
        target=(actual[0],actual[2],actual[3])
        brief.append(dict(episode=ep,screen=q.id,key=slate(q,a),action=a,select=pick,
                          guess=capture(pred),feedback=capture(target),
                          change=int(np.count_nonzero(q.x!=actual[0]))))
        model.update(q,a,actual,options)
    return model,dict(steps=brief,computations=model.work)


def play(args,name):
    models={}
    traces={}
    for policy in POLICIES:
        model,brief=practice(args,name,policy)
        models[policy]=model
        traces[policy]=brief
    past={t['key'] for h in traces.values() for t in h['steps']}
    images={t['screen'] for h in traces.values() for t in h['steps']}
    labels=[];forecasts=[]
    for trial in range(2):
        group='test'+str(trial)
        rng=Random(seed('eval',name,trial))
        for i,ep,game,q,pool in stream(args,name,group):
            a=choose('rndX',pool,None,q,rng,i)
            answers={}
            for policy,learner in models.items():
                estimates=learner.candidates(q,a)
                choice,pred=learner.select(estimates,a[0])
                answers[policy]=dict(selected=choice,guesses={k:capture(v) for k,v in estimates.items()})
            key=slate(q,a)
            forecasts.append(dict(trial=trial,episode=ep,key=key,screen=q.id,move=a,novel=key not in past,
                                  new_screen=q.id not in images,answers=answers))
            # No transition from evaluation is stored in any learner.
            actual=game.step(a)
            labels.append(dict(key=key,truth=capture((actual[0],actual[2],actual[3])),
                               change=int(np.count_nonzero(actual[0]!=q.x))))
    seal(args.out/(name+'.pred.json'),dict(training=traces,rows=forecasts))
    put(args.out/(name+'.truth.json'),labels)
    return name,len(labels)


def per_game(pred,labels):
    result={}
    rows=[]
    for t,y in zip(pred['rows'],labels,strict=True):
        if t['key']!=y['key']:raise ValueError('trajectory mismatch')
        hits={}
        for a,r in t['answers'].items():
            h={mode:float(g==y['truth']) for mode,g in r['guesses'].items()}
            h.update(learned=h[r['selected']],oracle=max(h.values()))
            hits[a]=h
        rows.append((t,y,hits))
    for mode in ('all','novel','new_screen','changed','large'):
        eligible=[h for t,y,h in rows if mode=='all' or bool(t.get(mode,False)) or
                  (mode=='changed' and y['change']>0) or (mode=='large' and y['change']>=16)]
        if not eligible:continue
        scores={a:{k:mean(h[a][k] for h in eligible) for k in eligible[0][a]} for a in POLICIES}
        scores['random']={k:mean(scores[a][k] for a in POLICIES if a.startswith('rnd'))
                          for k in scores['active']}
        result[mode]=dict(n=len(eligible),scores=scores)
    return result


def summary(directory,names):
    scores={n:per_game(unseal(directory/(n+'.pred.json')),read(directory/(n+'.truth.json'))) for n in names}
    report={}
    for mode in ('all','novel','new_screen','changed','large'):
        games=[r[mode] for r in scores.values() if mode in r]
        if not games:continue
        methods={a:{k:mean(r['scores'][a][k] for r in games) for k in games[0]['scores'][a]}
                 for a in games[0]['scores']}
        contrasts={a:signs([r['scores']['active']['learned']-r['scores'][a]['learned'] for r in games])
                   for a in ('visual','cycle','quota','random')}
        update=signs([r['scores']['active']['learned']-r['scores']['active']['relative'] for r in games])
        report[mode]=dict(games=len(games),steps=sum(v['n'] for v in games),arms=methods,
                          comparisons=contrasts,reweight=update)
    return dict(games=scores,summary=report)


def run(args):
    if args.stage=='held':check_code('f2')
    names=DEV if args.stage=='dev' else PLAY
    args.out.mkdir(parents=True,exist_ok=True)
    with ProcessPoolExecutor(max_workers=args.jobs) as pool:
        for item in pool.map(partial(play,args),names):print(item,flush=True)
    results=summary(args.out,names)
    put(args.out/'scores.json',results)
    for t,c in results['summary'].items():
        print(t,c['games'],c['steps'],{a:round(c['arms'][a]['learned'],4) for a in
                                   ('active','visual','cycle','random')},c['comparisons']['random'])


if __name__=='__main__':
    p=ArgumentParser()
    for key in ('engine','assets','out'):p.add_argument(key,type=Path)
    p.add_argument('stage',choices=('dev','held'))
    p.add_argument('--jobs',type=int,default=4)
    run(p.parse_args())
