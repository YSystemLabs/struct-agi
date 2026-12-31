"""Cross-check score layers without exposing the original boards and recordings."""
from collections import Counter
from panels import read,digest
from score import unseal


def audit(root):
    if not __debug__:raise ValueError('run without -O for audit')
    output=root/'output'
    for mode in ('main','lab','wide','regress'):
        d=unseal(output/(mode+'.json'))
        stats=read(output/(mode+'-scores.json'))
        assert set(stats['cases'])==set(d['rows'])
        for arm,r in stats['all']['arms'].items():
            vals=[v[arm] for v in stats['cases'].values()]
            assert sum(v['rank']==1 for v in vals)==r['hit']
            assert sum(v['rank']>0 for v in vals)==r['top5']
            for key,v in stats['cases'].items():
                guesses=d['rows'][key][arm]['answers']
                assert len(guesses)==v[arm]['count']<=5
                assert v[arm]['hash']==(guesses[0]['hash'] if guesses else None)
    a,b=[unseal(output/(s+'.json'))['rows'] for s in ('main','rotate')]
    assert len(a)==190 and len(b)==638
    for i,arms in a.items():
        j=max(int(k.split('.')[1]) for k in b if k.split('.')[0]==i)
        assert all(arms[arm]==r for arm,r in b[i+'.'+str(j)].items())
    for name in ('old','external'):
        choices=unseal(root/'acquire'/(name+'.json'))
        scores=read(root/'acquire'/(name+'-scores.json'))
        source=read(output/('regress.json' if name=='old' else 'main.json'))['rows']
        for i,t in choices.items():
            guesses=source[i]['guided']['answers']
            assert t['predictions']['all']==(guesses[0]['hash'] if guesses else digest(None))
        assert scores['report']['n']==len(choices)
    scope=root/'scope'
    from scope import summarize
    m=read(scope/'mechanism.json')
    assert summarize(m['cases'])==m['report']
    for t in read(scope/'repeat.json').values():
        assert summarize(t['cases'])==t['report']
        assert t['report']['active']['wrong']==0
    a2=read(scope/'arc3.json')
    a3=read(scope/'reuse.json')
    a4=read(scope/'render.json')
    for k,t in a4['traces'].items():
        for l,r,p in zip(a2['traces'][k]['steps'],a3['traces'][k]['steps'],t['steps'],strict=True):
            assert l['answer']==r['answer']==p['answer']
            assert r['key']==p['key']
            assert r['novel']==p['novel']
            for u in p['forecasts'].values():assert (u['frame']==p['target'])==(u['errors']==0)
    a5=read(scope/'adapt.json')
    a6=read(scope/'regroup.json')
    from regroup import describe
    for tag in ('forward','reverse'):
        groups=a6[tag]['traces']
        pooled=[r for t in groups.values() for r in t['steps']]
        assert all(a6[tag][k]==v for k,v in describe(pooled).items())
        for k,t in groups.items():
            for p,q in zip(a5[tag]['traces'][k]['rows'],t['steps'],strict=True):
                assert q['key']==p['key'] and t['demo']!=q['key']
                assert p['predictions']['shared']==q['predictions']['global']
                for row in q['predictions'].values():
                    assert row['frame']==(row['hash']==q['target'])
                    assert not row['joint'] or row['frame']
    a7=read(scope/'position.json')
    for k,t in a7['traces'].items():
        for x,y in zip(t['steps'],a6['forward']['traces'][k]['steps'],strict=True):
            assert x['key']==y['key']
            assert x['predictions']['row']['hash']==y['predictions']['generated']['hash']
            assert x['predictions']['box']['hash']==y['predictions']['generated']['hash']
    if (scope/'stress.json').exists():
        from stress import summarize as perturbation
        a8=read(scope/'stress.json')
        assert perturbation([r for v in a8['traces'].values() for r in v['steps']])==a8['report']
        for k,t in a8['traces'].items():
            for r,y in zip(t['steps'],a6['forward']['traces'][k]['steps'],strict=True):
                assert r['key']==y['key']
                assert r['clean']['generated']==y['predictions']['generated']['hash']
    from ask import minimum
    from relative import summarize as question_scores
    designs=read(scope/'ask.json')
    moved=read(scope/'relative.json')
    trials=[]
    for name,trial in designs['traces'].items():
        plan=trial['design']
        grid=plan['by_cell']
        candidates={(i,j):v for i,row in enumerate(grid) for j,v in enumerate(row) if v>=0}
        chosen,mask,prob=minimum(candidates)
        assert len(candidates)==plan['n'] and [list(p) for p in chosen]==plan['selection']
        assert mask==plan['discrimination'] and prob==plan['random_chance']
        trace=moved['traces'][name]
        for u,v in zip(trial['rows'],trace['rows'],strict=True):
            assert u['key']==v['key'] and u['full']==(v['fixed']==7)
        trials.extend(trace['rows'])
    assert question_scores(trials)==moved['pooled']
