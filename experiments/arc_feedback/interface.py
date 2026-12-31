"""Local driver for the pinned public ARC engine. Send only final observation and valid moves."""
from pathlib import Path
from hashlib import sha1
from functools import lru_cache
import sys
import random
import importlib.util
import numpy as np
from common import HERE,read

MANIFEST=read(HERE/'environments.json')
PATHS={Path(k).stem:k for k in MANIFEST['assets']}


def check(path,h):
    b=Path(path).read_bytes()
    if sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()!=h:
        raise ValueError('unexpected Git blob for '+str(path))


@lru_cache
def attach(engine):
    for k,h in MANIFEST['files'].items():check(engine/k,h)
    sys.path.insert(0,str(engine))
    import arcengine
    if Path(arcengine.__file__).resolve().parent!=(engine/'arcengine').resolve():
        raise ValueError('unexpected engine')
    return arcengine


@lru_cache
def load(engine,assets,name):
    api=attach(engine)
    rel=PATHS[name]
    src=assets/rel
    if not src.exists():src=assets/Path(rel).name
    check(src,MANIFEST['assets'][rel])
    spec=importlib.util.spec_from_file_location('_public_environment_'+name,src)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    return api,getattr(module,name.capitalize())


class Session:
    def __init__(self,engine,assets,name,run_seed):
        self.api,cls=load(engine,assets,name)
        random.seed(run_seed)
        np.random.seed(run_seed)
        self.env=cls()
        self.obs=self._issue(0,{})

    def _issue(self,ident,data):
        api=self.api
        result=self.env.perform_action(api.ActionInput(id=api.GameAction['ACTION'+str(ident) if ident else 'RESET'],data=data),raw=True)
        if not result.frame:raise ValueError('no observation')
        x=np.array(result.frame[-1],dtype=np.uint8,copy=True)
        if x.shape!=(64,64) or int(x.max())>15:raise ValueError('unexpected pixels')
        x.setflags(write=False)
        return (x,tuple(sorted(set(result.available_actions))),int(result.levels_completed),
                result.state.value)

    def step(self,action):
        i,x,y=action
        if i not in self.obs[1] or self.obs[3]!='NOT_FINISHED':raise ValueError('unavailable action')
        if i==6:
            if not 0<=x<64 or not 0<=y<64:raise ValueError('outside screen')
        elif (x,y)!=(-1,-1):raise ValueError('spurious coordinates')
        self.obs=self._issue(i,dict(x=x,y=y) if i==6 else {})
        return self.obs
