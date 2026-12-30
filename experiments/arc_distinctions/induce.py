"""Induce task-local distinctions. All fitting and tie breaks use demonstrations only."""
from dataclasses import dataclass

import numpy as np

from observations import observe, LOCAL, FIXED, GROUP, RAY, FAMILIES

BASE = (LOCAL, FIXED)
ARMS = {
    'local': ((LOCAL,), (LOCAL,)),
    'fixed': (BASE, BASE),
    'no_objects': ((LOCAL, RAY), (LOCAL, RAY)),
    'no_group': (BASE+(RAY,), BASE+(RAY,)),
    'matched': (FAMILIES, FAMILIES),
    'no_rays': (BASE+(GROUP,), BASE+(GROUP,)),
    'tests_only': (FAMILIES, BASE),
    'copies_only': (BASE, FAMILIES),
    'full': (FAMILIES, FAMILIES),
    'shuffle': (FAMILIES, FAMILIES),
}
MAX_TESTS, MAX_OUTPUTS, MAX_DEPTH, MAX_NODES, SHORTLIST = 2048, 96, 5, 9, 16


def bits(v):
    return int.from_bytes(np.packbits(v, bitorder='little').tobytes(), 'little')


@dataclass(frozen=True)
class Choice:
    name: str
    family: str
    cost: int
    mask: int
    values: np.ndarray


def build(features, sources, target, scrambled=False):
    """Return legal splits and possible leaf assignments with train-only bit masks."""
    fields = sorted(features[0], key=lambda k:k.cost)
    if scrambled:
        # Shuffle the extra fields jointly within each image, independent of labels.
        rng = np.random.default_rng(251230)
        perms = [rng.permutation(x.size) for x in sources]
    tests, paint = [], []
    for color in np.unique(target):
        paint.append(Choice('paint'+str(color), LOCAL, 1, bits(target==color),
                            np.full(sources[-1].size, color)))
    for f in fields:
        parts = [x[f] for x in features]
        if scrambled and f.family not in BASE:
            parts = [a[p] for a,p in zip(parts,perms)]
        data = np.concatenate(parts[:-1])
        if f.copy:
            cover = bits(data==target)
            if cover:
                paint.append(Choice(f.name, f.family, f.cost, cover, parts[-1]))
        if data.max()==data.min():
            continue
        levels = np.unique(data)
        if len(levels)>12:
            levels = np.unique(np.r_[levels[:6],levels[-2:]])
        def add(code, hits, pred, cost):
            v=bits(hits)
            if v and v.bit_count()<len(data):
                tests.append(Choice(code,f.family,cost,v,pred))
        for value in levels:
            add(f.name+'='+str(value), data==value, parts[-1]==value, f.cost+1)
        if not f.copy and len(levels)>=3:
            for value in levels[1:5]:
                add(f.name+'<='+str(value),data<=value,parts[-1]<=value,f.cost+2)
    return sorted(tests,key=lambda t:t.cost), sorted(paint,key=lambda t:t.cost)


def filtered(items, families, limit, universe, complement):
    """Common refinement budget. Equivalent masks have one cheapest representative."""
    keep = {}
    for item in items:
        if item.family not in families:
            continue
        signature = min(item.mask, universe ^ item.mask) if complement else item.mask
        keep.setdefault(signature,item)
        if len(keep)>=limit:
            break
    return list(keep.values())


class Induction:
    def __init__(self, bank, n, arms):
        self.all = (1<<n)-1
        self.tests = filtered(bank[0],arms[0],MAX_TESTS,self.all,True)
        self.paint = filtered(bank[1],arms[1],MAX_OUTPUTS,self.all,False)
        self.visited = self.work = self.max_depth = 0
        self.splits = []
        self.used = []


    def fit(self, mask, depth=0):
        """Each refinement must decrease training error or expose a pure child."""
        self.max_depth=max(self.max_depth,depth)
        n=mask.bit_count()
        actions=[]
        for i,p in enumerate(self.paint):
            hit=mask&p.mask
            if hit==mask:
                self.used.append(p.family)
                return p.values,p.name
            if hit:
                actions.append((hit.bit_count(), -i,hit))
        if not actions or depth>=MAX_DEPTH or self.visited>=MAX_NODES:
            return None
        self.visited+=1
        actions.sort(reverse=True)
        best_error = n-actions[0][0]
        short=actions[:SHORTLIST]
        # Retain every constant and identity even when a color is rare.
        short.extend(a for a in actions[SHORTLIST:] if self.paint[-a[1]].cost<=1)
        best, chosen = None, None
        known=set()
        for t in self.tests:
            m=mask&t.mask
            if not m or m==mask:
                continue
            canonical=min(m,mask^m)
            if canonical in known:
                continue
            known.add(canonical)
            self.work += len(short)
            size=m.bit_count()
            left=right=0
            for tot,_,cover in short:
                a=(cover&m).bit_count()
                if a>left:
                    left=a
                b=tot-a
                if b>right:
                    right=b
            err=n-left-right
            if err>=best_error and left<size and right<n-size:
                continue
            if err>=best_error and min(size,n-size)<2:
                continue
            # Prefer minimal residual conflicts, then cheap questions and balanced splits.
            key=(err,t.cost,-min(size,n-size))
            if best is None or key<best:
                best=key
                chosen=m,t
        if chosen is None:
            return None
        m,t=chosen
        self.used.append(t.family)
        self.splits.append([t.name,n,best_error,best[0]])
        yes=self.fit(m,depth+1)
        if yes is None:
            return None
        no=self.fit(mask^m,depth+1)
        if no is None:
            return None
        return np.where(t.values,yes[0],no[0]),[t.name,yes[1],no[1]]

    def solve(self, grid):
        fitted=self.fit(self.all)
        note=dict(tests=len(self.tests),leaves=len(self.paint),comparisons=self.work,
                  depth=self.max_depth,nodes=self.visited)
        if fitted is None:
            return None,note
        note.update(program=fitted[1],used=sorted(set(self.used)),splits=self.splits)
        return fitted[0].reshape(grid.shape).tolist(),note


def spaced(items,count):
    if count >= len(items):
        return items
    return [items[i*len(items)//count] for i in range(count)]


def execute(tree, grid):
    """Independent interpreter for replaying a discovered program with new inputs."""
    x=np.asarray(grid,dtype=int)
    obs={f.name:y for f,y in observe(x).items()}
    def apply(node):
        if isinstance(node,str):
            if node.startswith('paint'):
                return np.full(x.size,int(node[5:]))
            return obs[node]
        cond,yes,no=node
        if '<=' in cond:
            name,val=cond.split('<=')
            test=obs[name]<=int(val)
        else:
            name,val=cond.split('=')
            test=obs[name]==int(val)
        return np.where(test,apply(yes),apply(no))
    return apply(tree).reshape(x.shape).tolist()


def learn(demos, query, arms=None):
    if not demos or any(set(d)!={'input','output'} for d in demos):
        raise ValueError("require pairs, and a separate query without any answer")
    targets = [np.asarray(d['output'], dtype=int) for d in demos]
    grids = [np.asarray(d['input'], dtype=int) for d in demos]+[np.asarray(query,dtype=int)]
    if any(x.shape!=y.shape for x,y in zip(grids,targets)):
        raise ValueError("D1 requires same-sized input/output demonstrations")
    features=[observe(x) for x in grids]
    labels=np.concatenate([y.ravel() for y in targets])
    arms=tuple(arms or ARMS)
    out={}
    for scrambled in {name=='shuffle' for name in arms}:
        bank=build(features,grids,labels,scrambled)
        for name in arms:
            if (name=='shuffle')==scrambled:
                learner=Induction(bank,len(labels),ARMS[name])
                if name=='matched':
                    cap=Induction(bank,len(labels),ARMS['fixed'])
                    learner.tests=spaced(learner.tests,len(cap.tests))
                    core=[p for p in learner.paint if p.cost<=1]
                    others=[p for p in learner.paint if p.cost>1]
                    learner.paint=core+spaced(others,max(0,len(cap.paint)-len(core)))
                g,note=learner.solve(grids[-1])
                note['raw_tests']=sum(t.family in ARMS[name][0] for t in bank[0])
                out[name]=g,note
    return out
