"""Freeze predicted programs before scoring. Workers never receive labels or IDs."""
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from functools import partial
import argparse
import sys
from panels import read,write,digest
from relation import AXES,RADIUS
from program import Task,DEFAULT

D1=Path(__file__).resolve().parents[1]/'arc_distinctions'
ARMS=DEFAULT+('scrambled','unbiased')
MODES={'main':ARMS+('d1','d1_light'), 'rotate':('guided','fixed','d1'),
       'regress':('fixed','guided','scrambled','d1','d1_light'),
       'lab':ARMS, 'wide':('fixed','guided','scrambled','random101','unbiased')}


def predict(row,arms):
    task=Task(row)
    ret={}
    for arm in arms:
        if arm in ('d1','d1_light'):continue
        info=task.infer(arm)
        for x in info['answers']:
            x['hash']=digest(x.pop('grid'))
        ret[arm]=info
    if 'd1' in arms:
        if str(D1) not in sys.path:sys.path.insert(1,str(D1))
        from induce import learn
        lookup={'d1':'full','d1_light':'no_group'}
        names=[lookup[m] for m in arms if m in lookup]
        old=learn(row['demos'],row['query'],names) if task.valid else {}
        for m,key in lookup.items():
            if m not in arms:continue
            ans,rec=old.get(key,(None,{}))
            ret[m]=dict(answers=[] if ans is None else [dict(hash=digest(ans),program=rec['program'])],
                        work=rec.get('comparisons',0),pairs=[])
    return ret


def lockcheck():
    for line in (Path(__file__).parent/'docs/freeze.sha256').read_text().splitlines():
        from hashlib import sha256
        sig,rel=line.split(maxsplit=1)
        if sha256((Path(__file__).parent/rel).read_bytes()).hexdigest()!=sig:
            raise ValueError("Fitted procedure changed: "+rel)


def run(source,dest,mode,jobs):
    lockcheck()
    if (mode=='wide')!=(RADIUS==3):raise ValueError("use ARC_GROW_RADIUS=3 only for wide")
    data=read(source)
    def stripped(row):
        if set(row)!={'demos','query'}:
            raise ValueError('extra prompt fields')
        return dict(demos=[dict(input=t['input'],output=t['output']) for t in row['demos']],
                    query=row['query'])
    worker=partial(predict,arms=MODES[mode])
    with ProcessPoolExecutor(max_workers=jobs) as pool:
        rows=dict(zip(data,pool.map(worker,map(stripped,data.values()),chunksize=2),strict=True))
    obj=dict(mode=mode,axes=AXES,source=digest(data),rows=rows)
    write(dest,obj)
    write(str(dest)+'.seal',digest(obj))
    print(mode,len(data),digest(obj),flush=True)


if __name__=='__main__':
    cli=argparse.ArgumentParser()
    cli.add_argument('source',type=Path)
    cli.add_argument('output',type=Path)
    cli.add_argument('mode',choices=MODES)
    cli.add_argument('--jobs',type=int,default=4)
    args=cli.parse_args()
    run(args.source,args.output,args.mode,args.jobs)
