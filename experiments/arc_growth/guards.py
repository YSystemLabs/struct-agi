"""Guard synthesis from positive edits and cells a proposed action would damage.

Search only conjunctions of up to two predicates with one read or paint action.
The default is identity. No spatial condition is required a priori.
"""
import numpy as np


def conditional(tests, actions, universe, edit, self_values):
    if not edit:
        return [],0
    proposals=[]; work=0
    # A global action must be correct everywhere we need to edit.
    for action in [a for a in actions if a.mask & edit == edit][:12]:
        bad=universe^action.mask
        if not bad: continue
        guards={}
        for t in tests:
            work+=1
            if t.mask & edit==edit:
                inside=True
                rejects=bad&~t.mask
            elif t.mask & edit==0:
                inside=False
                rejects=bad&t.mask
            else:
                continue
            if rejects: guards.setdefault(rejects,(t,inside))
        def emit(terms):
            cost=action.cost
            code=action.name
            val=action.data
            for t,inside in reversed(terms):
                cost+=t.cost+1
                code=[t.name,code,'self'] if inside else [t.name,'self',code]
                val=np.where(t.data==inside,val,self_values)
            proposals.append((cost,code,val))
        if bad in guards:
            emit([guards[bad]])
            continue
        # Bound the number of alternative first predicates before looking at the second.
        for key in sorted(guards,key=lambda m:(-m.bit_count(),guards[m][0].cost))[:12]:
            need=bad^key
            for candidate,g in guards.items():
                work+=1
                if candidate&need==need:
                    emit([guards[key],g])
                    break
    return proposals,work
