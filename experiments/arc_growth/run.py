"""Local regeneration or audit of stored evidence. Never writes to the source datasets."""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import subprocess
import sys

from panels import read,digest
from score import unseal

HERE=Path(__file__).resolve().parent


def locked():
    for manifest in ('freeze','scope','replication'):
        for line in (HERE/'docs'/(manifest+'.sha256')).read_text().splitlines():
            sig,name=line.split(maxsplit=1)
            if sha256((HERE/name).read_bytes()).hexdigest()!=sig:
                raise ValueError(name+' differs from method record')


def regenerate(args):
    root=args.out.resolve()
    root.mkdir(parents=True,exist_ok=False)
    evidence=root/'evidence'
    ext=root/'external'
    base=root/'regression'
    out=evidence/'output'
    scope=evidence/'scope'
    acq=evidence/'acquire'
    for folder in (out,scope,acq):folder.mkdir(parents=True)
    def call(mod,*params,radius=2):
        env=dict(os.environ,ARC_GROW_RADIUS=str(radius),OMP_NUM_THREADS='1',
                 OPENBLAS_NUM_THREADS='1',PYTHONDONTWRITEBYTECODE='1')
        subprocess.run([sys.executable,mod+'.py',*map(str,params)],env=env,cwd=HERE,check=True)
    call('lab',ext)
    call('scope','lab',scope/'mechanism.json')
    call('repeat',scope/'repeat.json',min(args.jobs,4))
    def predict(source,mode):
        call('forecast',source,out/(mode+'.json'),mode,'--jobs',args.jobs,radius=3 if mode=='wide' else 2)
    for m in ('lab','wide'):
        predict(ext/(m+'.json'),m)
        call('score',ext,out,m)
    if args.arc2:
        if not args.external or not args.concept:raise ValueError('supply arc2, external and concept together')
        call('../arc_distinctions/split',args.arc2.resolve(),base)
        call('panels',args.arc2.resolve(),args.concept.resolve(),args.external.resolve(),ext)
        predict(ext/'test.json','main')
        predict(ext/'rotate.json','rotate')
        predict(base/'confirm.json','regress')
        call('score',ext,out,'main')
        call('score',base,out,'regress')
        for name,prompts,labels in [('external',ext/'test.json',ext/'test.gold.json'),
                                    ('old',base/'confirm.json',base/'confirm.labels.json')]:
            call('scope','natural',scope/(name+'.json'),prompts,labels)
            pred=acq/(name+'.json')
            call('acquire','predict',prompts,pred,args.jobs)
            call('acquire','score',pred,labels,acq/(name+'-scores.json'))
    if args.traces:
        for src,name in [('consensus','arc3'),('reuse','reuse'),('render','render'),
                         ('adapt','adapt'),('regroup','regroup'),('position','position'),('stress','stress'),('inside','inside')]:
            call(src,args.traces.resolve(),scope/(name+'.json'))
        call('ask',args.traces.resolve(),scope/'ask.json',min(args.jobs,3))
        call('relative',args.traces.resolve(),scope/'ask.json',scope/'relative.json')
    verify(evidence,partial=not (args.traces and args.arc2))


def verify(root,partial=False):
    if not root.is_dir():raise ValueError('missing evidence')
    files=read(HERE/'reference.json')['evidence']
    checked=0
    for name,expected in files.items():
        p=root/name
        if partial and not p.exists():continue
        if sha256(p.read_bytes()).hexdigest()!=expected:raise ValueError('changed evidence '+name)
        if name.endswith('.seal'):unseal(p.with_suffix(''))
        checked+=1
    if not checked:raise ValueError('no results')
    if not partial:
        from audit import audit
        audit(root)
    print('Matched',checked,'of',len(files),'evidence files')


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    group=parser.add_mutually_exclusive_group(required=True)
    group.add_argument('--out',type=Path)
    group.add_argument('--verify',type=Path)
    for key in ('arc2','concept','external','traces'):parser.add_argument('--'+key,type=Path)
    parser.add_argument('--jobs',type=int,default=4)
    opts=parser.parse_args()
    locked()
    if opts.verify:verify(opts.verify)
    else:regenerate(opts)
