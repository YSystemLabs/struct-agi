"""A finite language of observations. A field assigns one answer to each grid cell.

The only input here is a grid. Connected sets are equivalence classes of the
reflexive, symmetric, transitive closure of labelled adjacency. Group names
are local indices that are never exposed as predictive features.
"""
from dataclasses import dataclass

import numpy as np
from scipy import ndimage as ndi

LOCAL, FIXED, GROUP, RAY = "local", "fixed", "group", "ray"
FAMILIES = (LOCAL, FIXED, GROUP, RAY)
CROSS = ndi.generate_binary_structure(2, 1)
KING = ndi.generate_binary_structure(2, 2)
DIRS = ((-1,0), (1,0), (0,-1), (0,1), (-1,-1), (1,1), (-1,1), (1,-1))


@dataclass(frozen=True)
class Field:
    family: str
    name: str
    cost: int
    copy: bool = False


def partition(x, predicate, adjacency, bg):
    """Equality by color, or a single foreground mask, with an optional closure."""
    if adjacency == "any":
        return np.unique(x, return_inverse=True)[1].reshape(x.shape) + 1
    kernel = {"4": CROSS, "8": KING, "h": CROSS & (np.arange(3)[:, None] == 1),
              "v": CROSS & (np.arange(3)[None, :] == 1)}[adjacency]
    if predicate == "ink":
        return ndi.label(x != bg, kernel)[0]
    labels = np.zeros(x.shape, dtype=int)
    offset = 0
    for c in np.unique(x):
        mask = x == c
        part, n = ndi.label(mask, kernel)
        labels[mask] = part[mask] + offset
        offset += n
    return labels


def aggregate(x, ids, bg):
    """Group-by, reduce, compare groups, then project answers to member cells."""
    r, c = np.indices(x.shape)
    k = int(ids.max()) + 1
    n = np.bincount(ids.ravel(), minlength=k)
    good = ids > 0
    def bounds(z):
        lo, hi = np.full(k, 9999), np.full(k, -1)
        np.minimum.at(lo, ids, z)
        np.maximum.at(hi, ids, z)
        return lo, hi
    top, bot = bounds(r)
    left, right = bounds(c)
    h, w = bot-top+1, right-left+1
    h[0] = w[0] = n[0] = 0
    hist = np.bincount((ids*10+x).ravel(), minlength=k*10).reshape(k, 10)
    distinct = (hist > 0).sum(1)
    inside = (top > 0) & (left > 0) & (bot < x.shape[0]-1) & (right < x.shape[1]-1)
    edge = (top == 0).astype(int)+(left == 0)+(bot == x.shape[0]-1)+(right == x.shape[1]-1)
    on = (n > 0) & (hist[:, bg] < n)
    def scatter(tab):
        return np.where(good, tab[ids], -1)
    def other(color):
        return np.where(good, color[ids], x)
    for key, z in [('size', n), ('height', h), ('width', w),
                   ('inside', inside), ('edges', edge), ('full', n == w*h),
                   ('sign_hw', np.sign(h-w)), ('gap', w*h-n), ('colors', distinct),
                   ('minority', n-hist.max(1))]:
        yield key, scatter(z), False
    for key, z in [('size', n), ('height', h), ('width', w), ('colors', distinct)]:
        valid = z[on]
        freqs = np.bincount(valid, minlength=int(max(z))+1)
        yield key+'.count', scatter(np.where(on, freqs[z], 0)), False
        for kind, fun in [('min',min),('max',max)]:
            yield key+'.'+kind, scatter(on & (z == fun(valid, default=-1))), False
    yield 'edge_row', good & ((r==top[ids]) | (r==bot[ids])), False
    yield 'edge_col', good & ((c==left[ids]) | (c==right[ids])), False
    yield 'center', good & (2*r==top[ids]+bot[ids]) & (2*c==left[ids]+right[ids]), False
    yield 'mode', other(hist.argmax(1)), True
    unique = np.where(hist > 0, hist, x.size+1).argmin(1)
    yield 'rare', other(unique), True
    # Color on a component's outer rim. Measure from the cell side of each edge.
    rim = np.zeros((k,10), dtype=int)
    for axis in [0, 1]:
        for step in [-1, 1]:
            z = np.roll(ids, step, axis=axis)
            m = (z != ids) & good
            cut = [slice(None),slice(None)]
            cut[axis] = 0 if step == 1 else -1
            m[tuple(cut)] = False
            np.add.at(rim, (ids[m], np.roll(x, step, axis=axis)[m]),1)
    yield 'rim.mode', other(np.where(rim.sum(1)>0, rim.argmax(1), bg)), True
    yield 'rim.colors', scatter((rim>0).sum(1)), False


def offsets(x, a, b, pad):
    h, w = x.shape
    return np.pad(x, ((max(-a,0),max(a,0)),(max(-b,0),max(b,0))),
                  constant_values=pad)[max(a,0):max(a,0)+h, max(b,0):max(b,0)+w]


def sight(x, bg, dr, dc):
    """First non-background point strictly along a ray. Missing distance is 0."""
    h,w = x.shape
    out = np.full_like(x, bg)
    distance = np.zeros_like(x)
    if dr == 0:
        a,b = sight(x.T,bg,dc,dr)
        return a.T,b.T
    rows = range(h-2,-1,-1) if dr > 0 else range(1,h)
    sl = slice(max(-dc,0),w-max(dc,0))
    src = slice(max(dc,0),w-max(-dc,0))
    for i in rows:
        near = x[i+dr,src]
        d = distance[i+dr,src]
        out[i,sl] = np.where(near != bg, near, out[i+dr,src])
        distance[i,sl] = np.where(near != bg, 1, np.where(d > 0, d+1, 0))
    return out,distance


def observe(grid, families=FAMILIES):
    x = np.asarray(grid, dtype=np.int32)
    if x.ndim != 2 or not x.size or x.min()<0 or x.max()>9:
        raise ValueError('expected a rectangular ARC2 grid')
    h,w = x.shape
    counts = np.bincount(x.ravel(), minlength=10)
    order = np.argsort(-counts, kind="stable")
    bg = int(order[0])
    rare = int(np.where(counts>0,counts,x.size+1).argmin())
    ink = x != bg
    row, col = np.indices(x.shape)
    fields = {}
    def put(name, z, cost=2, copy=False, family=LOCAL):
        f = Field(family,name,cost,copy)
        assert f not in fields
        fields[f] = np.broadcast_to(z,x.shape).astype(np.int16).ravel()
    put("self", x, 0, True)
    put("mode", bg, 1, True)
    put("rare", rare, 2, True)
    put("second", order[1] if counts[order[1]] else bg, 2, True)
    put("ink", ink, 1)
    put("frequency", counts[x], 3)
    put("is_rare", x == rare, 2)
    for a,z,d in [("r",row,h),("c",col,w)]:
        put(a,z,4)
        put(a+'.opposite', d-1-z,4)
        put(a+'.edge', np.minimum(z, d-1-z),3)
        put(a+'.center',2*z==d-1,3)
        put(a+'.parity',z%2,3)
    put('parity',(row+col)%2,3)
    put('diagonal',row==col,3)
    put('border',(row==0)|(row==h-1)|(col==0)|(col==w-1),2)
    for name,z in [('flip_r',x[::-1]),('flip_c',x[:,::-1]),('half',x[::-1,::-1]),
                   ('transpose',x.T if h==w else x),('rot90',np.rot90(x) if h==w else x),
                   ('rot270',np.rot90(x,3) if h==w else x)]:
        put(name,z,2,True)
    for d in [1,2]:
        ns=[]
        for i,(a,b) in enumerate(DIRS):
            z = offsets(x,a*d,b*d,bg)
            ns.append(z)
            put('near%d.%d'%(d,i),z,1+d,True)
            if d==1:
                put('same%d'%i,z==x,2)
                put('ink%d'%i,z!=bg,2)
        if d==1:
            vals = np.stack(ns)
            for name,sl in [('four',slice(4)),('corner',slice(4,8)),('eight',slice(None))]:
                put(name+'.ink',(vals[sl]!=bg).sum(0),2)
                put(name+'.same',(vals[sl]==x).sum(0),2)
    if FIXED in families or GROUP in families:
        for conn in ['4','8','h','v','any']:
            fam = FIXED if conn=='4' else GROUP
            if fam not in families:
                continue
            for pred in (['color'] if conn=='any' else ['color','ink']):
                ids = partition(x, pred, conn, bg)
                for name, z, copy in aggregate(x,ids,bg):
                    cost = (2 if fam==FIXED else 3) + name.count('.')
                    put(pred+conn+'.'+name, z, cost, copy, fam)
    if RAY in families:
        def rel(name, z, cost=3, copy=False):
            put(name,z,cost,copy,RAY)
        rays,dists = [],[]
        for i,(dr,dc) in enumerate(DIRS):
            z,d = sight(x,bg,dr,dc)
            rays.append(z)
            dists.append(d)
            rel('ray%d'%i,z,3,True)
            rel('ray%d.seen'%i,d>0,2)
            rel('ray%d.dist'%i,d,4)
            rel('ray%d.same'%i,(d>0)&(z==x),3)
        for i in range(0,8,2):
            v,u = rays[i:i+2]
            a,b = dists[i:i+2]
            both=(a>0)&(b>0)
            prefix = 'axis%d.'%(i//2)
            rel(prefix+'seen',(a+b)>0,2)
            rel(prefix+'between',both,2)
            rel(prefix+'agree',both&(v==u),3)
            rel(prefix+'equal_distance',both&(a==b),4)
            rel(prefix+'near',np.where((a>0)&((a<=b)|(b==0)),v,u),3,True)
        vals,ds = np.stack(rays),np.stack(dists)
        for name,sl in [('orth',slice(4)),('diag',slice(4,8)),('all',slice(None))]:
            d = ds[sl]
            v = vals[sl]
            closest = np.where(d>0,d,999).argmin(0)
            rel(name+'.nearest',np.take_along_axis(v,closest[None],axis=0)[0],4,True)
            rel(name+'.seen', (d>0).sum(0))
            rel(name+'.span', ((d[::2]>0)&(d[1::2]>0)).sum(0))
        for name,axis in [('row',1),('col',0)]:
            hist = np.stack([(x==i).sum(axis,keepdims=True) for i in range(10)])
            rel(name+'.ink',ink.sum(axis,keepdims=True))
            rel(name+'.colors',(hist>0).sum(axis=0))
            hist[bg]=0
            rel(name+'.mode',np.where(hist.max(0)>0,hist.argmax(0),bg),3,True)
        for name,mask in [('nearest',ink),('other',~ink)]:
            if mask.any():
                dist,indices = ndi.distance_transform_edt(~mask,return_indices=True)
                res=x[tuple(indices)]
            else:
                dist,res=np.zeros_like(x),x
            rel(name+'.euclid2',np.rint(dist**2),4)
            rel(name+'.source',res,4,True)
    return fields
