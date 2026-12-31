"""Independent task generator. No call into the learned interpreter."""
from itertools import combinations
from random import Random
from panels import write


def directions():
    return [(a,b) for a in range(3) for b in range(-2,3) if (a,b)>(0,0)]


def grid(rng,pair,kind,test,signs,wide=False):
    h,w=(15,14) if test else (11,12)
    if wide: h,w=h+4,w+4
    palette=(4,5,6) if test else (1,2,3)
    for attempt in range(5000):
        x=[[rng.choice(palette) if rng.random()<(0.32 if kind!='path' else .13) else 0
            for _ in range(w)] for _ in range(h)]
        y=[r[:] for r in x]
        marked={(r,c) for r in range(h) for c in range(w) if x[r][c]}
        if kind=='path':
            for r in range(h):
                for c in range(w):
                    if x[r][c]:continue
                    near=[]
                    for (a,b),s in zip(pair,signs):
                        rr,cc=r+s*a,c+s*b
                        while 0<=rr<h and 0<=cc<w:
                            if x[rr][cc]:
                                near.append(x[rr][cc]);break
                            rr+=s*a;cc+=s*b
                    if len(near)==2 and near[0]==near[1]:
                        y[r][c]=near[0]
        else:
            remaining=set(marked)
            while remaining:
                u=remaining.pop()
                comp=[u]
                for r,c in comp:
                    for dr,dc in pair:
                        for sign in (-1,1):
                            z=r+dr*sign,c+dc*sign
                            if z in remaining:
                                remaining.remove(z);comp.append(z)
                if (kind=='palette' and len({x[r][c] for r,c in comp})>=2) or (kind=='size' and len(comp)>=3) or (kind=='touch' and any(
                        r in (0,h-1) or c in (0,w-1) for r,c in comp)):
                    for r,c in comp:y[r][c]=9
        changes=sum(a!=b for row,col in zip(x,y) for a,b in zip(row,col))
        if changes >= (2 if kind=='path' else 5) and len(marked)-changes>=5:
            return dict(input=x,output=y)
    raise ValueError("insufficient changes")


def generate(seed,groups=('size','touch','path'),wide=False):
    rng=Random(seed)
    prompts={};meta={};gold={}
    pairs=list(combinations(directions(),2))
    if wide:
        directions3=[(a,b) for a in range(4) for b in range(-3,4) if (a,b)>(0,0)]
        pairs=rng.sample([p for p in combinations(directions3,2) if any(
            max(map(abs,d))==3 for d in p)],36)
    for group in groups:
        for pair in pairs:
            signs=(rng.choice((-1,1)),rng.choice((-1,1)))
            k=f's{len(meta):03d}'
            examples=[grid(rng,pair,group,False,signs,wide) for _ in range(3)]
            q=grid(rng,pair,group,True,signs,wide)
            prompts[k]=dict(demos=examples,query=q['input'])
            gold[k]=q['output']
            meta[k]=dict(group=group,pair=pair,signs=signs)
    return prompts,gold,meta


if __name__=='__main__':
    import sys
    data=generate(int(sys.argv[1]))
    for item,suffix in zip(data,('.json','.labels.json','.meta.json')):
        write(sys.argv[2]+suffix,item)
