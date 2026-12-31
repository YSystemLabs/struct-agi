"""Induce a short conditional program. Rank on demonstrations, predict once."""
from dataclasses import dataclass
from itertools import product
import numpy as np
from relation import Lattice, bits
from guards import conditional
from search import probe, propose

LIMIT=96
DEFAULT=("base","fixed","guided","random101","random203","random307")


@dataclass(frozen=True)
class Expr:
    mask:int
    cost:int
    name:str
    data:np.ndarray


def compile_fields(fields,n,y):
    bank=[]
    for f in fields:
        data=f.data[:n]
        if f.copy:
            hit=bits(data==y)
            if hit:
                bank.append((True,Expr(hit,f.cost,f.name,f.data[n:])))
        values=np.unique(data)
        if len(values)<2: continue
        if len(values)>10:
            values=np.concatenate((values[:6],values[-2:]))
        for v in values:
            m=f.data==v
            bank.append((False,Expr(bits(m[:n]),f.cost+1,f.name+'='+str(int(v)),m[n:])))
        if not f.copy and len(values)>2:
            for v in values[1:4]:
                m=f.data<=v
                bank.append((False,Expr(bits(m[:n]),f.cost+2,f.name+'<='+str(int(v)),m[n:])))
    return bank


class TreeSearch:
    def __init__(self,bank,n):
        self.all=(1<<n)-1
        self.leaves=[]
        self.tests=[]
        seen=set()
        for leaf,g in sorted(bank,key=lambda p:p[1].cost):
            k=leaf,(g.mask if leaf else min(g.mask,self.all^g.mask))
            if k in seen: continue
            seen.add(k)
            if leaf: self.leaves.append(g)
            else: self.tests.append(g)
        self.actions=self.leaves[:96]
        self.tests=self.tests[:1400]
        self.work=self.nodes=0
        self.cache={}

    def search(self,m,depth=0):
        if (m,depth) in self.cache:
            return self.cache[m,depth]
        if self.nodes>=LIMIT:
            return []
        self.nodes+=1
        options=self.fit(m,depth)
        self.cache[m,depth]=options
        return options

    def fit(self,m,d):
        choices=[]; actions=[]
        for idx,g in enumerate(self.actions):
            hit=g.mask&m
            if hit==m: choices.append((g.cost,g.name,g.data))
            if hit: actions.append((hit.bit_count(),-idx,hit))
        if choices or d>=5 or not actions:
            return choices[:5]
        actions.sort(reverse=True)
        shortlist=actions[:12]+[v for v in actions[12:] if self.actions[-v[1]].cost<=1]
        n=m.bit_count()
        candidates=[]
        seen=set()
        for j,t in enumerate(self.tests):
            left=m&t.mask
            k=min(left,m^left)
            if k in seen or not k:continue
            seen.add(k)
            self.work+=len(shortlist)
            a=b=0
            for total,_,v in shortlist:
                v=(left&v).bit_count()
                if v>a:a=v
                if total-v>b:b=total-v
            size=left.bit_count()
            if a+b<=actions[0][0] and (min(size,n-size)<2 or (a<size and b<n-size)):continue
            candidates.append((n-a-b,t.cost,-min(size,n-size),j,left))
        width=5 if d==0 else (2 if d==1 else 1)
        for _,cost,_,j,left in sorted(candidates)[:width]:
            yes=self.search(left,d+1)
            if not yes: continue
            no=self.search(m^left,d+1)
            if not no:continue
            t=self.tests[j]
            for u,v in product(yes[:3],no[:3]):
                choices.append((cost+1+u[0]+v[0],[t.name,u[1],v[1]],np.where(t.data,u[2],v[2])))
        return sorted(choices,key=lambda x:x[0])[:(24 if d==0 else 4)]

    def solve(self,shape,edit,orig):
        out=[]; used=set()
        sparse,extra=conditional(self.tests,self.actions,self.all,edit,orig)
        self.work+=extra
        options=sorted(self.search(self.all)+sparse,key=lambda x:x[0])
        for cost,code,answer in options:
            res=answer.reshape(shape).tolist()
            key=tuple(map(tuple,res))
            if key in used:continue
            used.add(key)
            out.append(dict(cost=cost,program=code,grid=res))
            if len(out)==5:break
        return dict(answers=out,work=self.work,nodes=self.nodes,tests=len(self.tests))


class Task:
    def __init__(self,row):
        if set(row)!={'demos','query'}: raise ValueError('unexpected metadata')
        demos=row['demos']
        grids=[p['input'] for p in demos]+[row['query']]
        self.valid=bool(demos) and all(np.shape(t['input'])==np.shape(t['output']) for t in demos)
        if not self.valid: return
        self.b=b=Lattice(grids)
        self.target=y=np.concatenate([np.asarray(p['output']).ravel() for p in demos])
        self.scores,self.probes,self.conflicts=probe(b,y)
        self.core=compile_fields(b.base(),b.n,y)
        self.cache={}
        for c in np.unique(y):
            constant=Expr(bits(y==c),1,'paint'+str(int(c)),np.full(np.size(grids[-1]),c))
            self.core.append((True,constant))

    def extension(self,item):
        if item not in self.cache:
            it=self.b.axis(item) if isinstance(item,int) else self.b.pair(item)
            self.cache[item]=compile_fields(it,self.b.n,self.target)
        return self.cache[item]

    def infer(self,policy,forced=None):
        if not self.valid:
            return dict(answers=[],invalid=True)
        scores=self.scores
        if policy=='scrambled':
            # Shuffle desired values within each (demonstration, original color).
            # Only the proposal order changes. Final induction uses true demos.
            rng=np.random.default_rng(24931)
            y=self.target.copy()
            keys=self.b.board[:self.b.n]*10+self.b.x[:self.b.n]
            for key in np.unique(keys):
                m=keys==key
                y[m]=rng.permutation(y[m])
            scores=probe(self.b,y)[0]
        elif policy=='unbiased':
            scores=probe(self.b,self.target,prior_weight=0)[0]
        selected=propose(policy,scores) if forced is None else forced
        bank=list(self.core)
        # Stable enumeration independent of proposal order.
        for i in sorted(set(x for p in selected for x in p)):
            bank.extend(self.extension(i))
        for pair in sorted(selected):
            bank.extend(self.extension(pair))
        if len(selected)==3:
            bank.extend(compile_fields(self.b.unions(selected),self.b.n,self.target))
        res=TreeSearch(bank,self.b.n).solve(self.b.shape,bits(self.target!=self.b.x[:self.b.n]),
                                                 self.b.x[self.b.n:])
        res.update(pairs=selected,probes=self.probes,conflicts=self.conflicts)
        if res['answers']:
            values=environment(self.b,selected)
            for candidate in res['answers']:
                result=execute(candidate['program'],values)
                if not np.array_equal(result[:self.b.n],self.target):
                    raise ValueError("program does not replay on demonstrations")
                if not np.array_equal(result[self.b.n:],np.ravel(candidate["grid"])):
                    raise ValueError("query interpreter mismatch")
        return res


def predict(row,arms=DEFAULT):
    task=Task(row)
    return {name:task.infer(name) for name in arms}


def environment(lattice,pairs):
    labels={f.name:f.data for f in lattice.base()}
    for i in sorted(set(x for p in pairs for x in p)):
        labels.update({f.name:f.data for f in lattice.axis(i)})
    for p in pairs:
        labels.update({f.name:f.data for f in lattice.pair(tuple(p))})
    if len(pairs)==3:
        labels.update({f.name:f.data for f in lattice.unions(pairs)})
    return labels


def execute(code,env):
    if isinstance(code,str):
        if code.startswith('paint'):
            return np.full_like(env['self'],int(code[5:]))
        return env[code]
    name,a,b=code
    if '<=' in name:
        key,v=name.rsplit('<=',1)
        mask=env[key]<=int(v)
    else:
        key,v=name.rsplit('=',1)
        mask=env[key]==int(v)
    return np.where(mask,execute(a,env),execute(b,env))
