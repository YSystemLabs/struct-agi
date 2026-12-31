"""Development runs only."""
import sys
from concurrent.futures import ProcessPoolExecutor
from panels import read,write,digest
from program import predict


def one(item):
    row,y=item
    pp=predict(row)
    res={}
    for k,r in pp.items():
        answers=r['answers']
        res[k]=[bool(answers),bool(answers and answers[0]['grid']==y),any(t['grid']==y for t in answers),
                r['work'],len(answers)]
    return res


if __name__=='__main__':
    from pathlib import Path
    from statistics import mean
    source,dest=map(Path,sys.argv[1:])
    p=read(source.with_suffix('.json'))
    y=read(source.with_suffix('.labels.json'))
    with ProcessPoolExecutor(max_workers=7) as pool:
        data=dict(zip(p,pool.map(one,[(row,y[k]) for k,row in p.items()],chunksize=2)))
    write(dest,data)
    for a in next(iter(data.values())):
        v=list(zip(*(r[a] for r in data.values())))
        print(a,*[sum(z) for z in v[:3]],round(mean(v[3])),round(mean(v[4]),2))
