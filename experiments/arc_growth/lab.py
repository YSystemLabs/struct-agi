"""Prepare independent mechanism panels without exposing generator metadata."""
from panels import write,digest
from synthetic import generate
from pathlib import Path
import sys


def make(dest):
    for group,seed in (('lab',8321101),('wide',6254059)):
        wide=group=='wide'
        families=('size','touch','path','palette') if wide else ('size','touch','path')
        prompts,gold,meta=generate(seed,families,wide=wide)
        for kind,v in [('',prompts),('.gold',gold),('.meta',meta)]:
            write(dest/(group+kind+'.json'),v)
        print(group,len(prompts),digest(prompts),digest(gold))


if __name__=='__main__':
    make(Path(sys.argv[1]))
