"""B1. A generator independent of solver fields. Coordinates assign ground truth."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from random import Random
import argparse

from split import read,dump,digest
from experiment import seal, unseal
from induce import learn, execute

METHODS = ('local','fixed','full','shuffle')


def render(rng, family, target, conflict):
    """Place segments in disjoint tiles. Targets are known from placement, no flood fill."""
    colors = [i for i in range(1,10) if i!=target]
    side=24
    boards=[[[0]*side for _ in range(side)] for _ in range(3)]
    loc=[(a,b) for a in range(1,side,8) for b in range(1,side,8)]
    rng.shuffle(loc)
    shapes=[(n,0) for n in range(1,6)]
    if conflict:
        shapes.extend([(1,2),(3,1)])
    for (n,m),(r,c) in zip(shapes,loc):
        u,v=rng.sample(colors,2)
        if family=='diagonal':
            v=u
        cells=[(1,j,u,n) for j in range(n)]
        cells.extend((2 if family=='diagonal' else 1,n+j,v,m) for j in range(m))
        flip_r,flip_c,swap=[rng.randrange(2) for _ in range(3)]
        for a,b,hue,part in cells:
            if flip_r:
                a=5-a
            if flip_c:
                b=5-b
            if swap:
                a,b=b,a
            for board,value in zip(boards,[hue,target if part==3 else hue,target if m+n==3 else hue]):
                board[r+a][c+b]=value
    # Independent validation by traversing the image without any placement metadata.
    for idx in (1,2):
        check=verify_grid(boards[0],family,idx,target)
        if check!=boards[idx]:
            raise ValueError('placement changed the intended relation')
    return boards


def verify_grid(grid,family,idx,target):
    from collections import deque
    result=[r[:] for r in grid]
    remaining={(i,j) for i,row in enumerate(grid) for j,x in enumerate(row) if x}
    while remaining:
        root=remaining.pop()
        component=[root]
        stack=deque([root])
        while stack:
            i,j=stack.popleft()
            for a in (-1,0,1):
                for b in (-1,0,1):
                    p,q=i+a,j+b
                    if (p,q) not in remaining:
                        continue
                    if a*b and not (idx==2 and family=='diagonal'):
                        continue
                    if grid[p][q]!=grid[i][j] and not (idx==2 and family=='palette'):
                        continue
                    remaining.remove((p,q))
                    stack.append((p,q))
                    component.append((p,q))
        if len(component)==3:
            for i,j in component:
                result[i][j]=target
    return result


def generate(out, count=48):
    rng=Random(314159)
    prompts,answers={},{}
    for family in ['diagonal','palette']:
        for i in range(count):
            target=rng.randrange(1,10)
            x,y,z=render(rng,family,target,False)
            u,v,w=render(rng,family,target,True)
            q,a,b=render(rng,family,target,True)
            assert y==z and v!=w and a!=b and u!=q
            name=family+'-'+str(i)
            prompts[name]=[dict(demos=[dict(input=x,output=y),dict(input=u,output=last)],query=q)
                           for last in [v,w]]
            answers[name]=[a,b]
    dump(out/'b-prompts.json',prompts)
    dump(out/'b-labels.json',answers)


def pair(examples):
    assert examples[0]['query']==examples[1]['query']
    assert examples[0]['demos'][0]==examples[1]['demos'][0]
    assert examples[0]['demos'][1]['input']==examples[1]['demos'][1]['input']
    first,second=examples[0]['demos']
    query=examples[0]['query']
    old,meta=learn([first],query,['full'])['full']
    previous=execute(meta['program'],second['input']) if old is not None else None
    detail=[]
    for p in examples:
        guesses=learn(**p,arms=METHODS)
        row={k:digest(v) if v is not None else None for k,(v,note) in guesses.items()}
        row['prefix']=digest(old) if old is not None else None
        row['conflict']=previous is not None and previous!=p['demos'][-1]['output']
        row['program']=guesses['full'][1].get('program')
        detail.append(row)
    return dict(before=meta.get('program'),after=detail)


def run(out,jobs=4):
    generate(out)
    prompts=read(out/'b-prompts.json')
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        results=dict(zip(prompts,pool.map(pair,prompts.values()),strict=True))
    seal(results,out/'boundary')
    data=unseal(out/'boundary')
    labels=read(out/'b-labels.json')
    report={}
    for kind in ['diagonal','palette','all']:
        cases=[k for k in data if kind=='all' or k.startswith(kind)]
        n_conflict=n_repaired=0
        for k in cases:
            for row,y in zip(data[k]['after'],labels[k]):
                n_conflict+=int(row['conflict'])
                n_repaired+=int(row['conflict'] and row['full']==digest(y))
        both={name:sum(all(row[name]==digest(y) for row,y in zip(data[k]['after'],labels[k]))
                       for k in cases) for name in METHODS+('prefix',)}
        report[kind]=dict(pairs=len(cases),both=both,conflicts=n_conflict,repaired=n_repaired)
    dump(out/'boundary-score.json',report)
    return report


if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    p.add_argument('--jobs',type=int,default=4)
    args=p.parse_args()
    print(run(args.out,args.jobs))
