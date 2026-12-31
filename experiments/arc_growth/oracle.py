"""Hidden world for G4. Queue traversal and rule tests independent of the learner."""
from collections import deque
from random import Random

OFFSETS=tuple(sorted((i,j) for i in range(-4,5) for j in range(-4,5) if (i,j)>(0,0)))
RULES=('size2','size3','size4','size5','colors2','colors3','edge','height4','width4')


def target(x,dirs,name):
    h,w=len(x),len(x[0])
    y=[row[:] for row in x]
    pending={(i,j) for i in range(h) for j in range(w) if x[i][j]}
    moves=tuple((k*a,k*b) for a,b in dirs for k in (-1,1))
    while pending:
        q=deque([pending.pop()])
        group=[]
        while q:
            i,j=q.popleft()
            group.append((i,j))
            for a,b in moves:
                z=i+a,j+b
                if z in pending:
                    q.append(z)
                    pending.remove(z)
        if name.startswith('size'):
            yes=len(group)>=int(name[-1])
        elif name.startswith('colors'):
            yes=len({x[i][j] for i,j in group})>=int(name[-1])
        elif name=='edge':
            yes=any(i in (0,h-1) or j in (0,w-1) for i,j in group)
        else:
            proj=[pt[int(name=='width4')] for pt in group]
            yes=max(proj)-min(proj)+1>=4
        if yes:
            for i,j in group:y[i][j]=9
    return y


def sample(rand,dirs,name,test):
    # Long isolated chains need a board large enough to be geometrically possible.
    min_dim=8
    if len(dirs)==1:
        gap=max(map(abs,dirs[0]))
        if name.startswith('size'):min_dim=max(min_dim,(int(name[-1])-1)*gap+3)
        if name=='colors3':min_dim=max(min_dim,2*gap+3)
        if name in ('height4','width4'):min_dim=max(min_dim,3*gap+3)
    for trial in range(1500):
        side=min_dim+rand.randrange(4)+(5 if test else 0)
        rho=rand.uniform(.10,.29) if len(dirs)>1 else rand.uniform(.17,.47)
        palette=[5,6,7,8] if test else [1,2,3,4]
        x=[[rand.choice(palette) if rand.random()<rho else 0 for _ in range(side)] for _ in range(side)]
        y=target(x,dirs,name)
        if any(9 in row for row in y) and any(v in palette for row in y for v in row):
            return x,y,trial
    raise ValueError((name,dirs,'generation failed'))


def tasks(seed=9138053):
    rand=Random(seed)
    for name in RULES:
        for count in range(1,8):
            for rep in range(2):
                draws=0
                while True:
                    dirs=tuple(sorted(rand.sample(OFFSETS,count)))
                    if name not in ('height4','width4') or any(v[int(name=='width4')] for v in dirs):break
                    draws+=1
                boards=[sample(rand,dirs,name,i==7) for i in range(8)]
                yield f'{name}-{count}-{rep}',dirs,name,boards,draws
