"""Build task-local hypotheses for equivalence of legal click outcomes.

Hypotheses depend on pixels and candidate actions only. A 'label' is an opaque key to
the full transition already observed. Predictions can only replay such an outcome.
"""
from collections import Counter
from random import Random
import numpy as np
from scipy import ndimage
from scipy.spatial.distance import cdist
from scenes import parts
from common import seed

ARMS=('active','cover','spread','order','disagree','visual','mass','blind')+tuple('random'+str(i) for i in range(8))
BUDGETS=(1,2,4,8,16)


def matches(a):
    return (a[:,None]==a[None,:]).astype(float)


def maps(image,points):
    """A bank of soft equivalence relations. Distances and colors are not learned offline."""
    coords=np.array([(y,x) for _,x,y in points])
    y,x=coords.T
    block=parts(image)[y,x]
    colors=image[y,x]
    rgb=matches(colors)
    segment=matches(block)
    dist=cdist(coords,coords)
    smooth=lambda scale:np.exp(-dist/scale)
    hist=[]
    present=np.unique(image)
    for width in (5,13):
        vector=np.stack([ndimage.uniform_filter((image==c).astype(float),size=width,mode='nearest')[y,x]
                         for c in present],axis=1)
        hist.append(np.exp(-cdist(vector,vector,'cityblock')*1.7))
    # Position-sensitive 2-D neighborhoods at three ranges.
    padded=np.pad(image,8,constant_values=16)
    values=[]
    for r in (1,4,8):
        for i,j in ((-r,0),(r,0),(0,-r),(0,r),(-r,-r),(-r,r),(r,-r),(r,r)):
            values.append(padded[y+i+8,x+j+8])
    stamp=np.exp(-cdist(np.stack(values,axis=1),np.stack(values,axis=1),'hamming')*4)
    models=[rgb,segment,smooth(7),smooth(16),rgb*smooth(16),segment*smooth(16),
            hist[0],hist[1],stamp,stamp*rgb,.5*segment+.5*stamp*rgb]
    for axis in (y,x):
        stripe=matches(axis//8)
        models.extend([rgb*stripe,stripe*smooth(20)])
    weights=np.array([1.3,2.3,1.2,.8,1.8,1,1,1,1.2,1,1,.25,.25,.25,.25])
    return np.stack(models),weights/weights.sum(),dist


def weights_for(kernels,prior,labels,update):
    """Reward nearest-neighbor agreement, penalize confident counterexamples."""
    n=len(labels)
    if not update or n<2:return prior
    ii=np.arange(n)
    scores=kernels.copy()
    scores[:,ii,ii]=-1
    nn=scores.argmax(axis=2)
    sim=scores.max(axis=2)
    ids=np.array(labels)
    agree=ids[nn]==ids
    evidence=np.where(agree,.32*sim,-1.1*sim)
    log=np.log(prior)+evidence.sum(axis=1)/np.sqrt(max(1,n/5))
    p=np.exp(log-log.max())
    return p/p.sum()


class Belief:
    def __init__(self,image,points):
        self.k,self.prior,self.d=maps(image,points)

    def estimate(self,ids,ys,targets,update=True):
        size=len(ids)
        labels=list(dict.fromkeys(ys))
        weights=weights_for(self.k[:,ids][:,:,ids],self.prior,ys,update)
        if not size:return weights,None,[],None
        matrix=np.eye(len(labels))[[labels.index(y) for y in ys]]
        affinity=self.k[:,targets][:,:,ids]
        top=affinity.max(axis=2)
        # For tied nearest neighbors use their empirical response distribution.
        mask=affinity>=top[:,:,None]-1e-10
        votes=(mask@matrix)/mask.sum(axis=2)[:,:,None]
        base=matrix.mean(axis=0)
        confidence=np.minimum(1.,top*1.3)
        preds=confidence[:,:,None]*votes+(1-confidence[:,:,None])*base
        probs=(preds*weights[:,None,None]).sum(axis=0)
        novelty=((1-top)*weights[:,None]).sum(axis=0)
        return weights,probs,labels,novelty

    def select(self,ids,ys,policy):
        n=self.d.shape[0]
        left=[i for i in range(n) if i not in ids]
        if policy=='order':return left[0]
        if policy=='spread':
            score=self.d[left][:,ids].min(axis=1) if ids else -self.d[left].sum(axis=1)
            return left[int(np.argmax(score))]
        w,p,labels,gap=self.estimate(ids,ys,left,policy not in ('cover','blind','visual'))
        affinity=(self.k[:,left][:,:,left]*w[:,None,None]).sum(axis=0)
        if not ids:return left[int(np.argmax(affinity.mean(axis=1)))]
        ambiguity=1-p.max(axis=1)
        old=(self.k[:,left][:,:,ids]*w[:,None,None]).sum(axis=0).max(axis=1)
        gain=np.maximum(affinity-old[None,:],0)
        total=gain.sum(axis=1)
        if policy in ('active','blind'):
            # Prefer uncovered relations while still valuing ambiguity in observed responses.
            risk=ambiguity if policy=='active' else np.zeros_like(ambiguity)
            score=1-old+.35*gap+.38*total/(1+total.max())+.8*risk
        elif policy=='mass':
            # Potential coverage gain plus disagreement in the neighborhood being tested.
            score=total+1.4*(gain@ambiguity)+.7*ambiguity+gap*.15
        elif policy=='cover':score=total
        elif policy=='visual':score=1-old
        elif policy=='disagree':score=ambiguity+1e-5*total
        else:raise KeyError(policy)
        return left[int(np.argmax(score))]

    def predict(self,ids,ys,target,update):
        _,p,labels,_=self.estimate(ids,ys,target,update)
        return [labels[i] for i in p.argmax(axis=1)]


def experiment(x,pool,test,query,base_seed):
    model=Belief(x,pool)
    # A separate instance for scoring. The selection model never sees test coordinates.
    evaluate=Belief(x,pool+test)
    target=list(range(len(pool),len(pool)+len(test)))
    rows={}
    for arm in ARMS:
        order=list(range(len(pool)))
        if arm.startswith('random'):Random(seed('order',base_seed,arm)).shuffle(order)
        ids=[];ys=[];results={}
        for i in range(max(BUDGETS)):
            j=order[i] if arm.startswith('random') else model.select(ids,ys,arm)
            if j in ids:raise ValueError('requery')
            y=query(pool[j])
            ids.append(j)
            ys.append(y)
            if len(ids) in BUDGETS:
                main=evaluate.predict(ids,ys,target,True)
                frozen=evaluate.predict(ids,ys,target,False)
                mode=Counter(ys).most_common(1)[0][0]
                results[str(len(ids))]=dict(main=main,frozen=frozen,mode=mode)
        rows[arm]=dict(ids=ids,outcomes=ys,predictions=results)
    return rows
