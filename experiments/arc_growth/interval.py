"""Conditional interval propagation. No generator, task name or target at prediction time."""
from dataclasses import dataclass
from functools import reduce
from operator import and_, or_


def axes(radius):
    return tuple((a,b) for a in range(radius+1) for b in range(-radius,radius+1) if a or b>0)


AXES=axes(4)
PREDICATES=('size2','size3','size4','size5','colors2','colors3','edge','height4','width4')


def bits(mask):
    while mask:
        bit=mask & -mask
        yield bit
        mask ^= bit


@dataclass(frozen=True)
class Band:
    predicate: int
    lo: int
    hi: int


class Board:
    """Node indices follow nonzero cells in row-major order. Label masks use those indices."""
    def __init__(self,grid,offsets=AXES):
        self.h,self.w=len(grid),len(grid[0])
        self.grid=grid
        self.pos=[(i,j) for i,row in enumerate(grid) for j,v in enumerate(row) if v]
        self.n=len(self.pos)
        self.all=(1<<self.n)-1
        self.axes=offsets
        self.edges=[]
        self.cache={}
        self.value=[grid[i][j] for i,j in self.pos]
        index={p:k for k,p in enumerate(self.pos)}
        self.used=0
        for t,(a,b) in enumerate(offsets):
            pairs=[(k,index[i+a,j+b]) for k,(i,j) in enumerate(self.pos) if (i+a,j+b) in index]
            self.edges.append(pairs)
            if pairs:self.used|=1<<t

    def label(self,target):
        if len(target)!=self.h or any(len(row)!=self.w for row in target):
            raise ValueError('dimensions')
        if any(not x and y for row,other in zip(self.grid,target) for x,y in zip(row,other)):
            raise ValueError('changes_zero')
        return sum(1<<k for k,(i,j) in enumerate(self.pos) if target[i][j]!=self.value[k])

    def exclude(self,mask):
        return sum(1<<t for t,pairs in enumerate(self.edges)
                   if any(((mask>>i)^(mask>>j))&1 for i,j in pairs))

    def evaluate(self,choice):
        choice &= self.used
        if choice in self.cache:return self.cache[choice]
        parent=list(range(self.n))
        def root(i):
            while parent[i]!=i:
                parent[i]=parent[parent[i]]
                i=parent[i]
            return i
        for bit in bits(choice):
            for i,j in self.edges[bit.bit_length()-1]:
                a,b=root(i),root(j)
                if a!=b:parent[b]=a
        groups={}
        for i in range(self.n):groups.setdefault(root(i),[]).append(i)
        result=[0]*len(PREDICATES)
        for g in groups.values():
            n=len(g)
            ncolors=len({self.value[i] for i in g})
            rows,cols=zip(*(self.pos[i] for i in g))
            a,b=min(rows),max(rows)
            c,d=min(cols),max(cols)
            flags=(n>=2,n>=3,n>=4,n>=5,ncolors>=2,ncolors>=3,
                   a==0 or c==0 or b==self.h-1 or d==self.w-1,b-a>=3,d-c>=3)
            nodes=sum(1<<i for i in g)
            for i,yes in enumerate(flags):
                if yes:result[i]|=nodes
        self.cache[choice]=tuple(result)
        return self.cache[choice]


def infer(examples,propagate=True):
    """Each item is a Board and a binary edit mask. Returns a sound outer approximation."""
    if not examples:raise ValueError('no demonstrations')
    directions=examples[0][0].axes
    upper=(1<<len(directions))-1
    for b,y in examples:
        if b.axes!=directions or y & ~b.all:raise ValueError('inconsistent input')
        upper &= ~b.exclude(y)
    bands=[]
    for p in range(len(PREDICATES)):
        def misses(s):
            return any(y & ~b.evaluate(s)[p] for b,y in examples)
        def extra(s):
            return any(b.evaluate(s)[p] & ~y for b,y in examples)
        lo,hi=0,upper
        while not (misses(hi) or extra(lo)):
            if not propagate:
                bands.append(Band(p,lo,hi))
                break
            must=reject=0
            for bit in bits(hi ^ lo):
                if misses(hi ^ bit):must|=bit
                if extra(lo | bit):reject|=bit
            if must & reject:break
            if not (must or reject):
                bands.append(Band(p,lo,hi))
                break
            lo |= must
            hi &= ~reject
    return bands


def bounds(bands,query):
    if not bands:raise ValueError('no compatible hypothesis')
    return (reduce(and_,(query.evaluate(b.lo)[b.predicate] for b in bands)),
            reduce(or_,(query.evaluate(b.hi)[b.predicate] for b in bands)))


def envelope(bands):
    return reduce(and_,(v.lo for v in bands)),reduce(or_,(v.hi for v in bands))


def choose(policy,pool,seen,bands):
    """No access to withheld labels or to the query. Ties preserve input order."""
    def priority(i):
        if policy=='passive':return 0
        if policy=='dense':return pool[i].n
        if policy!='active':raise ValueError(policy)
        lo,hi=bounds(bands,pool[i])
        return (hi^lo).bit_count()
    return max((i for i in range(len(pool)) if i not in seen),key=priority)
