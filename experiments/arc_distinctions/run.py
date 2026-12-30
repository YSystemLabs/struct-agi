"""Run all frozen panels from local data, or audit a previously exported bundle."""
from pathlib import Path
from hashlib import sha256
import argparse
import csv
import json
import os

from split import prepare, digest, dump, read

ROOT=Path(__file__).resolve().parent
STEMS=('dev2','confirm','composition','boundary','crop','rotation','extra/concept','extra/generated',
       'extra/confirm-guard','extra/concept-guard','extra/generated-guard','extra/shifted-guard','extra/veto')
OUTPUTS=(('data/split.json',)+tuple(k+'.json' for k in STEMS)+tuple(k+'-score.json' for k in STEMS[:6])
         +('replay.json','replay-score.json','extra/transfer-score.json','extra/guard-score.json','extra/veto-score.json'))


def check_locks():
    for path in sorted((ROOT/'docs').glob('*.sha256')):
        for line in path.read_text().splitlines():
            val,name=line.split(maxsplit=1)
            if sha256((ROOT/name).read_bytes()).hexdigest()!=val:
                raise ValueError(f'{name} differs from {path.name}')


def verify(out):
    check_locks()
    expected=read(ROOT/'reference.json')['results']
    if set(expected)!=set(OUTPUTS):
        raise RuntimeError('unexpected files in reference')
    for key in OUTPUTS:
        if digest(read(out/key))!=expected[key]:
            raise ValueError(f'changed: {key}')
    for key in STEMS:
        if (out/(key+'.sha256')).read_text().split()[0]!=sha256((out/(key+'.json')).read_bytes()).hexdigest():
            raise ValueError(f'broken forecast seal: {key}')
    print(f'OK: {len(OUTPUTS)} canonical files, {len(STEMS)} forecast seals, source and study locks.')


def export(out):
    def table(name,columns,rows):
        with (out/name).open('x',encoding='utf-8-sig',newline='') as stream:
            w=csv.writer(stream)
            w.writerow(columns)
            w.writerows(rows)
    scores=read(out/'confirm-score.json')
    predictions=read(out/'confirm.json')['rows']
    d2=read(out/'composition-score.json')
    extra=read(out/'composition.json')['rows']
    rotation=read(out/'rotation-score.json')['methods']
    names=['local','fixed','shuffle','matched','full','no_group','no_rays','no_objects','tests_only',
           'copies_only','prefix','guarded','single','pair','sets']
    rows=[]
    for k,v in predictions.items():
        programs=[v['full'].get('program'),extra[k]['pair'].get('program')]
        rows.append([k,*[int(k in (scores if m in scores else d2)[m]['solved']) for m in names],
                     int(v['prefix']['conflict']),int(k in rotation['full']['solved']),
                     int(k in rotation['pair']['solved']),*[json.dumps(p) if p else '' for p in programs]])
    table('cases.csv',['id',*names,'prefix_conflict','all_full','all_pair','full_program','pair_program'],rows)
    table('methods.csv',['method','fit','hits','n','mean_tests','mean_mask_comparisons',
                         'full_wins','full_losses','paired_sign_p'],
          ([m,v['fit'],v['hit'],v['n'],v['mean_tests'],v['mean_comparisons'],len(v['gained']),
            len(v['lost']),v['p']] for m,v in scores.items()))
    old=read(out/'crop-score.json')['cases']
    table('crop.csv',['id','legacy_coverage','aligned_hit','coverage','common','reachable','hit','program'],
          ([k,int(z['legacy']),int(z['aligned_hit']),int(z['covered']),int(bool(z['common'])),
            int(z['reachable']),int(z['hit']),z['program']] for k,z in old.items()))
    extra=read(out/'extra/transfer-score.json')
    table('transfer.csv',['panel','id','fixed','full','single','pair','sets'],
          ([p,k,*[int(v[x]) for x in ('fixed','full','single','pair','sets')]]
           for p in ['concept','generated'] for k,v in extra[p]['cases'].items()))


def reproduce(arc,concept,recordings,out,jobs):
    check_locks()
    import experiment,compose,crop,boundary,replay,transfer,robust,guard,veto
    out.mkdir(parents=True,exist_ok=False)
    info=prepare(arc,out/'data')
    expected=read(ROOT/'reference.json')['results']
    if digest(info)!=expected['data/split.json']:
        raise ValueError("training data changed")
    for panel,stem in [('dev','dev2'),('confirm','confirm')]:
        experiment.predict(out/'data'/(panel+'.json'),out/stem,jobs)
        if digest(experiment.unseal(out/stem))!=expected[stem+'.json']:
            raise ValueError("forecast mismatch before scoring")
        experiment.score(out/stem,out/'data'/(panel+'.labels.json'),out/(stem+'-score.json'))
    print("Main study done",flush=True)
    crop.run(out/'data',out,jobs)
    boundary.run(out,jobs)
    compose.run(out/'data',out,jobs)
    print("Object and relation checks done",flush=True)
    robust.run(out/'data',out,jobs)
    print("Rotation audit done",flush=True)
    replay.run(recordings,out)
    transfer.run(arc,concept,out/'extra',jobs)
    guard.run(arc,concept,out,jobs)
    veto.run(arc,concept,out,jobs)
    export(out)
    verify(out)


if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('--verify',type=Path)
    ap.add_argument('--arc2',type=Path)
    ap.add_argument('--concept',type=Path)
    ap.add_argument('--traces',type=Path)
    ap.add_argument('--out',type=Path)
    ap.add_argument('--jobs',type=int,default=4)
    a=ap.parse_args()
    if a.verify:
        verify(a.verify)
    elif all((a.arc2,a.concept,a.traces,a.out)):
        for var in ['OPENBLAS_NUM_THREADS','OMP_NUM_THREADS','MKL_NUM_THREADS']:
            os.environ[var]='1'
        reproduce(a.arc2,a.concept,a.traces,a.out,a.jobs)
    else:
        ap.error('use --verify FOLDER, or --arc2 DIR --concept DIR --traces DIR --out NEW_FOLDER')
