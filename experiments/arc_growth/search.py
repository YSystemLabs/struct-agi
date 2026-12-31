"""Conflict witnesses on the training cells and budgeted relation expansion."""
from itertools import combinations
from random import Random
import numpy as np
from relation import AXES, PAIRS, ALL, bits

# Three fixed lattice bases, covering six directions and the same number of projections.
FIXED=((0,1),(2,3),(4,5))
SEEDS=(101,203,307)


def probe(lattice, target, prior_weight=1):
    """Local, link and single-axis observations shared by all expansion policies.

    For two buckets of cells with the same input and different edits, measure
    how far a predicate separates the buckets. Absolute separation is zero
    for a balanced, uninformative split. Count agreement along links separately.
    """
    n=lattice.n
    x=lattice.x[:n]
    edits=x!=target
    label=np.where(edits,target,10)
    homogeneous=[]
    for value in np.unique(x):
        mask=x==value
        # Equal weight per conflicting pair of effect types within a source color.
        groups=[bits(mask&(label==v)) for v in np.unique(label[mask])]
        for a,b in combinations(groups,2):
            homogeneous.append((a,b,a.bit_count(),b.bit_count()))
    xrole=lattice.ink[:n]
    support=[]
    masks=[]
    links=[]
    stable=[]
    for a,b in AXES:
        vals=[]
        same=conflict=0
        flow=[]
        for sign in [1,-1]:
            j=lattice.move((sign*a,sign*b))[:n]
            ok=(j>=0)&xrole[j]
            # -1 is masked outside the board. No lookup into another example.
            near=np.where(ok,x[j],-1)
            k=lattice.move((2*sign*a,2*sign*b))[:n]
            far=(k>=0)&xrole[k]
            active=ok&xrole&(edits|edits[j])
            same+=int((active&(label==label[j])).sum())
            conflict+=int((active&(label!=label[j])).sum())
            mark,dist=lattice.walk((sign*a,sign*b))
            # No two-axis closures in this proposal. Retain only copy support per axis.
            flow.append(int(((dist[:n]>0)&(mark[:n]==target)&edits).sum())/max(1,int(edits.sum())))
            vals.append((bits(ok),bits(ok|far),bits(near==x),near))
        links.append((same-5*conflict)/(2*max(1,int(edits.sum()))))
        stable.append(conflict==0 and same>=4)
        support.append(max(flow))
        masks.append(vals)
    pre={}
    def merit(mask):
        if mask not in pre:
            pre[mask]=sum(abs((a&mask).bit_count()/na-(b&mask).bit_count()/nb)
                           for a,b,na,nb in homogeneous)/max(1,len(homogeneous))
        return pre[mask]
    scores=[]
    for vs in masks:
        best=max(merit(m) for v in vs for m in v[:3])
        copy=max(int(((v[3]==target)&edits).sum()) for v in vs)/max(1,int(edits.sum()))
        scores.append(max(best,copy))
    order={}
    for a,b in PAIRS:
        joint=max(merit(p[t]&q[t]) for p in masks[a] for q in masks[b] for t in (0,1))
        bonus=links[a]+links[b]
        evidence=joint+0.4*(scores[a]+scores[b])+0.55*bonus
        prior=0.25*((a,b) in FIXED[:2])+0.09*(b<4)
        value=max(evidence, 1.55*min(support[a],support[b])+0.25*joint,
                  2.0*min(links[a],links[b])+0.6*bonus)+prior*prior_weight
        cert=int(stable[a] and stable[b])
        carries=int(min(support[a],support[b])==1)
        order[a,b]=round(value+3*(cert+carries),10)
    return order,len(pre),len(homogeneous)


def propose(policy,scores,k=3):
    if policy=="base":
        return []
    if policy=="fixed":
        return list(FIXED[:k])
    if policy.startswith("random"):
        ids=list(ALL)
        Random(int(policy[6:])).shuffle(ids)
        return [tuple(sorted(ids[2*i:2*i+2])) for i in range(k)]
    if policy not in ("guided","scrambled","unbiased"):
        raise KeyError(policy)
    used=set()
    choice=[]
    for a,b in sorted(PAIRS,key=lambda p:(-scores[p],max(p),sum(p),p)):
        if a not in used and b not in used:
            choice.append((a,b))
            used.update((a,b))
            if len(choice)==k:
                break
    return choice
