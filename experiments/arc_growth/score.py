"""Read sealed programs only after prediction. Score with no label-based filtering."""
from math import comb
from statistics import mean
from collections import Counter
from pathlib import Path
import csv
import sys

from panels import read,write,digest


def unseal(path):
    data=read(path)
    if read(str(path)+'.seal')!=digest(data):raise ValueError("forecast seal broken")
    return data


def paired(hit,base):
    a,b=len(hit-base),len(base-hit)
    n=a+b
    p=min(1.0,2*sum(comb(n,j) for j in range(min(a,b)+1))/2**n)
    return dict(gains=a,losses=b,net=a-b,p=round(p,8))


def summarize(cases,ids,arms):
    ids=list(ids)
    def correct(m,k=1):
        return {i for i in ids if 0<cases[i][m]['rank']<=k}
    rows={}
    for m in arms:
        a=[cases[i][m] for i in ids]
        hit=correct(m)
        stat=dict(n=len(ids),hit=len(hit),top5=len(correct(m,5)),
                  fit=sum(v['count']>0 for v in a),selected=sum(v['known'] for v in a),
                  work=round(mean(v['work'] for v in a),1),compared=paired(hit,correct('fixed')))
        rows[m]=stat
    g,f=correct('guided'),correct('fixed')
    both={i for i in ids if cases[i]['guided']['count'] and cases[i]['fixed']['count']}
    diff={i for i in both if cases[i]['guided']['hash']!=cases[i]['fixed']['hash']}
    summary=dict(arms=rows,added=sorted(g-f),lost=sorted(f-g),disagree=len(diff),
                 both_wrong=len(diff-g-f),same_choice=sum(cases[i]['_same'] for i in ids),
                 any_first=len(set().union(*(correct(m) for m in arms))),
                 any_top5=len(set().union(*(correct(m,5) for m in arms))),
                 vs_old=paired(g,correct("d1")) if "d1" in arms else None)
    if 'random307' in arms:
        summary["random_average"]=round(mean(rows[m]["hit"] for m in arms if m.startswith('random')),2)
    return summary


def group(path,source,meta,gold,out):
    d=unseal(path)
    if d['source']!=digest(source):raise ValueError('wrong prompts')
    data=d['rows']
    arms=list(next(iter(data.values())))
    if set(data)!=set(gold) or set(gold)!=set(source):raise ValueError("label mismatch")
    cases={};axes=d['axes']
    for key,res in data.items():
        row={}
        y=digest(gold[key])
        for arm,a in res.items():
            guesses=[v['hash'] for v in a['answers']]
            if len(guesses)!=len(set(guesses)) or len(guesses)>5:raise ValueError("candidate error")
            known='pair' in meta[key] and sorted(axes.index(p) for p in meta[key]['pair']) in a['pairs']
            row[arm]=dict(rank=guesses.index(y)+1 if y in guesses else 0, count=len(guesses),
                          work=a.get('work',0),known=known,hash=guesses[0] if guesses else None)
        row['_same']=sorted(res['guided'].get('pairs',[]))==sorted(res['fixed'].get('pairs',[]))
        cases[key]=row
    subsets={'all':list(cases)}
    for k,detail in meta.items():
        for attr in ('source','group'):
            if attr in detail:subsets.setdefault(detail[attr],[]).append(k)
        if 'near' in detail and not detail['near']:subsets.setdefault('clean',[]).append(k)
    report={name:summarize(cases,rows,arms) for name,rows in subsets.items()}
    report['cases']=cases
    write(out/(d['mode']+'-scores.json'),report)
    with (out/(d['mode']+'.csv')).open('x',encoding='utf-8-sig',newline='') as file:
        w=csv.writer(file)
        w.writerow(['id','source','near','model','count','first','rank','work','axis_match','proposed','program'])
        for i,res in data.items():
            info=meta[i]
            for m,a in res.items():
                val=cases[i][m]
                code=a['answers'][0]['program'] if val['count'] else None
                w.writerow([i,info.get('source',info.get('group')),int(info.get('near',False)),m,val['count'],
                            int(val['rank']==1),val['rank'],val['work'],int(val['known']) if 'pair' in info else '',
                            str(a.get('pairs',[])),str(code)])
    print(d['mode'],'n,fit,hit,top5,selected,work')
    for m,s in report['all']['arms'].items():
        print(m,*[s[k] for k in ('n','fit','hit','top5','selected','work')])
    print('guided vs fixed',report['all']['arms']['guided']['compared'])
    return report


def score_main(source,out):
    meta=read(source/'meta.json')
    if digest(meta)!='10e4a9062894089b51c5a08b24e50cd7e5e841a0dfb944694dc1d4b8587863c5':
        raise ValueError("source metadata changed")
    r=unseal(out/'rotate.json')
    main=unseal(out/'main.json')
    assert r['source']==meta['rotate'] and main['source']==meta['x']
    gold=read(source/'test.gold.json')
    rot=read(source/'rotate.gold.json')
    assert digest(gold)==meta['y'] and digest(rot)==meta['truths']
    group(out/'main.json',read(source/'test.json'),meta['meta'],gold,out)
    dd={}
    for arm in ('fixed','guided','d1'):
        hit=set()
        for key,answer in rot.items():
            result=r['rows'][key][arm]['answers']
            if result and result[0]['hash']==digest(answer):hit.add(key)
        success=[]
        for k,row in meta['meta'].items():
            keys=[f"{k}.{j}" for j in range(row['n'])]
            assert r['rows'][keys[-1]][arm]==main['rows'][k][arm]
            if all(i in hit for i in keys):success.append(k)
        dd[arm]=dict(all=len(success),ids=success,folds=len(hit),n=len(rot))
    dd['paired']=paired(set(dd['guided']['ids']),set(dd['fixed']['ids']))
    write(out/'stability.json',dd)
    print('stability',[(k,dd[k]['all'],dd[k]['folds']) for k in ('fixed','guided','d1')])


def report(source,out,kind):
    if kind=='main':
        score_main(source,out)
    elif kind=='regress':
        data=read(source/'confirm.json')
        group(out/'regress.json',data,{k:{} for k in data},read(source/'confirm.labels.json'),out)
    else:
        group(out/(kind+'.json'),read(source/(kind+'.json')),read(source/(kind+'.meta.json')),
              read(source/(kind+'.gold.json')),out)


if __name__=='__main__':
    report(Path(sys.argv[1]),Path(sys.argv[2]),sys.argv[3])
