"""Separate, non-official auxiliary games; verified local sources only."""
from functools import lru_cache
import sys,random,inspect,importlib.util
from pathlib import Path
import numpy as np
from common import HERE,read,seed
from interface import Session,attach,check

SPEC=read(HERE/'community.json')
NAMES={Path(k).stem:k for k in SPEC['files'] if k.startswith('games/')}
assert len(NAMES)==56


@lru_cache
def utils(root):
    for path,signature in SPEC['files'].items():
        if path.startswith('utils/'):check(root/path,signature)
    sys.path.insert(0,str(root))
    import utils as imported
    if Path(imported.__file__).resolve()!=(root/'utils/__init__.py').resolve():
        raise ValueError('conflicting utils module')


@lru_cache
def game_type(engine,root,name):
    api=attach(engine)
    utils(root)
    rel=NAMES[name]
    src=root/rel
    if not src.exists():src=root/Path(rel).name
    check(src,SPEC['files'][rel])
    spec=importlib.util.spec_from_file_location('_community_'+name,src)
    module=importlib.util.module_from_spec(spec)
    sys.modules[spec.name]=module
    spec.loader.exec_module(module)
    cls,=[v for v in vars(module).values() if isinstance(v,type)
          and v.__module__==module.__name__ and issubclass(v,api.ARCBaseGame)]
    return api,cls


class Extra(Session):
    def __init__(self,engine,assets,name,run_seed):
        self.api,cls=game_type(engine,assets,name)
        random.seed(run_seed)
        np.random.seed(run_seed)
        kw={'seed':run_seed} if 'seed' in inspect.signature(cls).parameters else {}
        self.env=cls(**kw)
        self.obs=self._issue(0,{})
