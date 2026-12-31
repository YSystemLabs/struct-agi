"""A streaming bank of conditional pixel rewrites learned from real actions only."""
from collections import Counter,defaultdict
from dataclasses import dataclass
import numpy as np
from common import image_hash

EXPERTS=('nothing','absolute','button','anchor','relative','modal')


def corners(x):
    """Four extrema-derived reference points per visible color."""
    refs={}
    for c in np.unique(x):
        y,z=np.where(x==c)
        for i,r in enumerate([y.min(),y.max()]):
            for j,s in enumerate([z.min(),z.max()]):
                refs[4*int(c)+2*i+j]=int(r),int(s)
    return refs


class View:
    def __init__(self,obs):
        x,self.actions,self.level,self.status=obs
        self.x=x
        self.anchors=corners(x)
        self.colors=np.bincount(x.ravel(),minlength=16)/4096
        self.tiny=x[1::3,1::3]
        self.id=image_hash(x)
        self.border=np.pad(x,6,constant_values=16)

    def signature(self,action):
        a,x,y=action
        if a!=6:return None
        return self.border[y:y+13:3,x:x+13:3]

    def origins(self,action):
        a,x,y=action
        return {-1:(0,0),**({-2:(y,x)} if a==6 else {}),**self.anchors}


@dataclass
class Record:
    before:View
    action:tuple
    event:tuple
    edits:dict
    shapes:dict


def difference(view,action,result):
    a=view.x
    z,_,level,status=result
    r,s=np.where(a!=z)
    codes=a[r,s].astype(int)*16+z[r,s]
    edits={}
    offsets={}
    origins=view.origins(action)
    for code in np.unique(codes):
        t=codes==code
        coords=np.stack([r[t],s[t]],axis=1).astype(np.int16)
        key=(int(code),len(coords))
        edits[key]=coords
        # Anchor choices use visible color boxes and the click, never engine entities.
        offsets[key]={k:(coords-v).astype(np.int8).tobytes() for k,v in origins.items()}
    event=(level-view.level,status,tuple(sorted(edits)))
    return Record(view,action,event,edits,offsets)


def template(support,key,vote):
    c,n=key
    def order(item):
        (anchor,form),times=item
        # Penalize chance ties and very distant reference points.
        norm=np.abs(np.frombuffer(form,dtype=np.int8).astype(int)).mean()
        priority=0 if anchor==-2 else 1 if anchor>=0 and anchor//4 in divmod(c,16) else 2
        return -times,priority,norm,anchor
    return min(vote.items(),key=order)[0]


class Learner:
    def __init__(self):
        self.past=defaultdict(list)
        self.counts=defaultdict(Counter)
        self.cache={}
        self.mistakes=defaultdict(Counter)
        self.examples=Counter()
        self.work=0

    def proximity(self,q,action):
        old=self.past.get(action[0],[])
        if not old:return []
        sig=q.signature(action)
        scores=[]
        for item in old:
            b=item.before
            screen=(q.tiny!=b.tiny).mean()+.25*np.abs(q.colors-b.colors).sum()
            same_level=1.0 if q.level!=b.level else 0.
            pointer=0.
            if sig is not None:
                dy=abs(action[2]-item.action[2]);dx=abs(action[1]-item.action[1])
                other=b.signature(item.action)
                pointer=(sig!=other).mean()+.5*(sig[2,2]!=other[2,2])+.35*(dy+dx)/128
            scores.append(float(screen+pointer+same_level))
        return scores

    def patch(self,q,action,ex,style):
        z=q.x.copy()
        refs=q.origins(action)
        for (code,n),points in ex.edits.items():
            src,dst=divmod(code,16)
            if style=='absolute':
                p=points
            elif style=='button':
                if action[0]!=6:p=points
                else:p=points+np.array([action[2]-ex.action[2],action[1]-ex.action[1]])
            else:
                key=(action[0],code,n)
                if key not in self.cache:
                    vote=self.counts[key]
                    self.cache[key]=template(len(vote),(code,n),vote)
                anchor,form=self.cache[key]
                if anchor not in refs:continue
                p=np.frombuffer(form,dtype=np.int8).reshape(-1,2).astype(np.int16)+refs[anchor]
            r,c=p.T
            if r.min()<0 or c.min()<0 or r.max()>=64 or c.max()>=64:continue
            ok=q.x[r,c]==src
            if style!='relative' or np.all(ok):z[r[ok],c[ok]]=dst
        return z,q.level+ex.event[0],ex.event[1]

    def candidates(self,q,a,costs=None):
        self.work+=1
        null=(q.x,q.level,q.status)
        old=self.past.get(a[0],[])
        if not old:return {k:null for k in EXPERTS}
        if costs is None:costs=self.proximity(q,a)
        idx=int(np.argmin(costs))
        close=old[idx]
        out={'nothing':null}
        for k in ('absolute','button','anchor','relative'):
            out[k]=self.patch(q,a,close,k)
        usual=Counter(v.event for v in old).most_common(1)[0][0]
        modal=min((i for i,v in enumerate(old) if v.event==usual),key=lambda i:costs[i])
        out['modal']=self.patch(q,a,old[modal],'relative')
        return out

    def select(self,candidates,token):
        # Only errors on previously revealed transitions influence the selector.
        order=('relative','button','absolute','anchor','modal','nothing')
        def loss(k):
            return self.mistakes[token][k]+.25*self.mistakes[None][k]
        pick=min(order,key=loss)
        return pick,candidates[pick]

    def update(self,q,action,result,predictions):
        token=action[0]
        z,_,l,state=result
        for k,(p,t,u) in predictions.items():
            errors=int(np.count_nonzero(p!=z))
            failed=errors>0 or t!=l or u!=state
            cost=int(failed)+.25*min(1.,errors/32)
            self.mistakes[token][k]+=cost
            self.mistakes[None][k]+=cost
        record=difference(q,action,result)
        self.past[token].append(record)
        for (code,n),forms in record.shapes.items():
            k=token,code,n
            self.counts[k].update(forms.items())
            self.cache.pop(k,None)
        self.examples[token]+=1

    def proposal(self,q,a,adaptive):
        costs=self.proximity(q,a)
        count=len(costs)
        if not count:return 4.
        novelty=min(1.,min(costs))
        bonus=.4/np.sqrt(count)
        if not adaptive:return novelty+bonus
        options=self.candidates(q,a,costs)
        chosen=self.select(options,a[0])[1]
        dis=[]
        for k,g in options.items():
            if k=='nothing':continue
            pixels=np.count_nonzero(g[0]!=chosen[0])
            dis.append(min(1.,np.log1p(pixels)/np.log(65)+.25*(g[1:]!=chosen[1:])))
        return novelty+bonus+1.1*float(np.mean(dis))
