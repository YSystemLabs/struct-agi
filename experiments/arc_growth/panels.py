"""Prepare train-only task streams. All labels are sealed away from prediction."""
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import numpy as np

SOURCES = ("Mini-ARC","arc-community","dbigham","nosound")


def read(path):
    return json.loads(Path(path).read_text())


def packed(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':')).encode()


def digest(x):
    return sha256(packed(x)).hexdigest()


def write(path, x):
    path=Path(path)
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('xb') as stream:
        stream.write(packed(x)+b'\n')


def training(path,kind):
    path=Path(path)
    if path.is_file():
        obj=read(path)
        return {k:(v["train"] if isinstance(v,dict) else v) for k,v in obj.items()}
    if kind=="arc":
        return {p.stem:read(p)['train'] for p in sorted(path.glob('*.json'))}
    if kind=="concept":
        files=[p for p in path.glob('corpus/*/*.json') if p.stem.endswith(('7','8','9','10'))]
    else:
        files=[p for group in SOURCES for p in (path/'dataset'/group).rglob('*.json')]
    return {p.relative_to(path).as_posix():read(p)['train'] for p in sorted(files)}


def signature(x):
    # Canonicalize position symmetries and all bijective palette renamings.
    def canon(a):
        ids={}
        return a.shape, bytes(ids.setdefault(v,len(ids)) for v in a.ravel().tolist())
    a=np.asarray(x)
    return min(canon(v) for j in range(4) for v in (np.rot90(a,j),np.rot90(a,j).T))


def split(arc,concept,external,dest):
    sets=[training(p,k) for p,k in zip((arc,concept,external),('arc','concept','external'))]
    assert list(map(len,sets))==[1000,64,202]
    xs=[e["input"] for data in sets for pairs in data.values() for e in pairs]
    exact=Counter(map(digest,xs))
    similar=Counter(map(signature,xs))
    meta, reasons = {}, Counter()
    prompts, labels, rot, truths = {}, {}, {}, {}
    for i,(name,pairs) in enumerate(sorted(sets[2].items())):
        group=name.split('/')[1]
        assert group in SOURCES
        if len(pairs)<2:
            reasons[group+'/few']+=1
            continue
        *train,q=pairs
        if any(np.shape(t['input'])!=np.shape(t['output']) for t in train):
            reasons[group+'/dimensions']+=1
            continue
        if exact[digest(q['input'])]!=1:
            reasons[group+'/duplicate']+=1
            continue
        key=f'e{i:03d}'
        prompts[key]=dict(demos=train,query=q['input'])
        labels[key]=q['output']
        meta[key]=dict(source=group, path=name, near=similar[signature(q['input'])]>1, n=len(pairs))
        for j,t in enumerate(pairs):
            rid=f'{key}.{j}'
            rot[rid]=dict(demos=pairs[:j]+pairs[j+1:],query=t['input'])
            truths[rid]=t['output']
    data=dict(meta=meta, omitted=dict(reasons), inputs=list(map(digest,sets)),
              x=digest(prompts), y=digest(labels), rotate=digest(rot), truths=digest(truths))
    for k,v in [('test',prompts),('test.gold',labels),('meta',data),('rotate',rot),('rotate.gold',truths)]:
        write(Path(dest)/(k+'.json'),v)
    print(len(prompts),len(rot),Counter(v['source'] for v in meta.values()),reasons,
          'near',sum(v['near'] for v in meta.values()),'seal',digest(data))


if __name__=='__main__':
    import sys
    split(*sys.argv[1:])
