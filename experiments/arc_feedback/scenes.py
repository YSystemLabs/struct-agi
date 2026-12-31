"""Control of public action sequences. No solver access to environment objects."""
from pathlib import Path
from hashlib import sha256
from time import monotonic
import random
import numpy as np
from scipy import ndimage
from common import HERE,read,put,digest,image_hash,seed
from interface import PATHS,Session

DEV=('sb26','s5i5','ls20','tu93')
PLAY=tuple(n for n in PATHS if n not in DEV)
KEYS=('ls20','tu93','g50t','tr87','wa30','re86')
TAP=tuple(n for n in PLAY if n not in KEYS)
assert len(TAP)==17 and len(PLAY)==21


def parts(x):
    total=0
    ids=np.zeros(x.shape,dtype=np.int32)
    for c in np.unique(x):
        mask=x==c
        m,n=ndimage.label(mask)
        ids[mask]=m[mask]+total
        total+=n
    return ids


def clicks(x,rng,n):
    """Half of slots aim for equal area, half aim for equal component; skip duplicate pixels."""
    ids=parts(x).ravel()
    blocks=np.split(np.argsort(ids,kind='stable'),np.cumsum(np.bincount(ids)[1:-1]))
    used=set()
    points=[]
    for j in range(n):
        k=None
        for _ in range(100):
            v=rng.randrange(4096) if j%2==0 else int(rng.choice(rng.choice(blocks)))
            if v not in used:
                k=v
                break
        if k is None:
            k=rng.randrange(4096)
            while k in used:k=(k+1)%4096
        used.add(k)
        points.append((6,k%64,k//64))
    return points


def split_points(x,rng):
    raw=clicks(x,rng,128)
    out=[]
    for start in (0,2):
        pool=[p for i,p in enumerate(raw) if i%4 in (start,start+1)]
        rng.shuffle(pool)
        out.append(pool)
    return out


def common_action(obs,rng,j):
    x,ids,_,_=obs
    keys=[t for t in ids if t!=6]
    if 6 in ids and (not keys or rng.random()<.5):
        return clicks(x,rng,2)[j%2]
    return (rng.choice(keys),-1,-1)


def input_key(obs):
    x,a,l,s=obs
    return digest([image_hash(x),a,l,s])


def response(obs):
    x,_,l,s=obs
    return digest([image_hash(x),l,s])


class Decision:
    def __init__(self,args,name,base,run_seed,actions,obs):
        self.init=(args.engine,args.assets,name,run_seed)
        self.prefix=tuple(actions)
        self.x=obs[0]
        self.state=input_key(obs)
        self.null=response(obs)
        self.cache={}
        self.name=name
        self.marker=base

    def issue(self,move):
        s=Session(*self.init)
        for a in self.prefix:s.step(a)
        if input_key(s.obs)!=self.state:raise ValueError('prefix mismatch')
        return response(s.step(move))

    def query(self,move):
        if move not in self.cache:
            self.cache[move]=self.issue(move)
        return self.cache[move]


def decisions(args,name):
    start=seed('common-start',name)
    rng=random.Random(seed('prefix-trajectory',name))
    s=Session(args.engine,args.assets,name,start)
    actions=[]
    seen=set()
    units=[]
    for step in range(9):
        x,a,l,status=s.obs
        if status!='NOT_FINISHED' or not a:break
        if step%4==0 and 6 in a and input_key(s.obs) not in seen:
            seen.add(input_key(s.obs))
            units.append(Decision(args,name,step,start,actions,s.obs))
        if step==8:break
        actions.append(common_action(s.obs,rng,step))
        s.step(actions[-1])
    return units


def panel(unit):
    return split_points(unit.x,random.Random(seed('samples',unit.name,unit.marker)))


def diagnostic(args,name):
    from collections import Counter
    begin=monotonic()
    for d in decisions(args,name):
        pool,test=panel(d)
        labels=[d.query(v) for v in pool+test]
        counts=Counter(labels)
        print(name,d.marker,len(counts),counts[d.null],counts.most_common(1)[0][1],
              all(d.issue(v)==d.cache[v] for v in (pool[0],test[-1])),
              round(monotonic()-begin,2),flush=True)


if __name__=='__main__':
    from argparse import ArgumentParser
    p=ArgumentParser()
    p.add_argument('engine',type=Path)
    p.add_argument('assets',type=Path)
    args=p.parse_args()
    for name in DEV[:2]:diagnostic(args,name)
