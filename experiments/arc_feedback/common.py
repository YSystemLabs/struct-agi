"""Shared identifiers, local result records and paired statistics."""
from pathlib import Path
from hashlib import sha256
import json
import math
import itertools
import numpy as np

HERE=Path(__file__).resolve().parent


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8'))


def packed(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()


def digest(obj):
    return sha256(packed(obj)).hexdigest()


def put(path,obj):
    path=Path(path)
    path.parent.mkdir(exist_ok=True,parents=True)
    with path.open('xb') as f:f.write(packed(obj)+b'\n')


def seal(path,obj):
    put(path,obj)
    put(str(path)+'.seal',digest(obj))


def unseal(path):
    data=read(path)
    if digest(data)!=read(str(path)+'.seal'):raise ValueError('changed predictions')
    return data


def check_code(name):
    for ln in (HERE/'docs'/(name+'.sha256')).read_text().splitlines():
        sig,rel=ln.split(maxsplit=1)
        if sha256((HERE/rel).read_bytes()).hexdigest()!=sig:raise ValueError('changed '+rel)


def image_hash(x):
    return sha256(np.ascontiguousarray(x,dtype=np.uint8).tobytes()).hexdigest()


def signs(d):
    up=sum(x>1e-12 for x in d)
    down=sum(x< -1e-12 for x in d)
    n=up+down
    p=min(1.,sum(math.comb(n,i) for i in range(min(up,down)+1))*2/2**n)
    return dict(win=up,loss=down,tie=len(d)-n,p=p,mean=float(np.mean(d)))


def seed(*keys):
    return int(digest(keys)[:8],16)
