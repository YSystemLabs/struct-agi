"""Offline audit or full reproduction from local inputs. No automatic downloads."""
from argparse import ArgumentParser
import os
from pathlib import Path
import shutil
import subprocess
import sys

from common import HERE
from audit import verify, grid_targets


def reproduce(a):
    root = a.out.resolve()
    root.mkdir(parents=True, exist_ok=False)
    data = root/'evidence'
    data.mkdir()
    env = dict(os.environ, OMP_NUM_THREADS='1', OPENBLAS_NUM_THREADS='1', PYTHONDONTWRITEBYTECODE='1')

    def run(file, *args):
        print('Running', file, flush=True)
        subprocess.run([sys.executable, str(HERE/file), *map(str, args), '--jobs', str(a.jobs)],
                       env=env, check=True)

    inputs = (a.engine, a.games)
    extended = (*inputs, a.community)
    run('clicks.py', *inputs, data/'f1', 'both')
    run('trajectory.py', *inputs, data/'f2', 'held')
    run('grid.py', a.arc2, a.old_concept or a.concept, a.old_external or a.external,
        a.concept, a.external, root/'grids')
    shutil.copytree(root/'grids/evidence', data/'f3')
    grid_targets(root/'grids/partitions', data/'f3')
    for group in ('earlier', 'extra'):
        run('fork.py', *extended, data/('f4-'+group), group)
    run('value.py', *extended, data/'f5')
    run('factors.py', *extended, data/'f6')
    run('crossover.py', *extended, data, data/'f6b')
    run('capacity.py', *extended, data, data/'f6c')
    run('pairs.py', *extended, data, data/'f7')
    verify(data)


if __name__ == '__main__':
    parser = ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--verify', type=Path, metavar='EVIDENCE')
    mode.add_argument('--out', type=Path, metavar='NEW_DIRECTORY')
    required = ('engine', 'games', 'community', 'arc2', 'concept', 'external')
    for k in (*required, 'old-concept', 'old-external'):
        parser.add_argument('--'+k, type=Path)
    parser.add_argument('--jobs', type=int, default=4)
    args = parser.parse_args()
    if args.verify:
        verify(args.verify)
    else:
        for k in required:
            if not getattr(args, k) or not getattr(args, k).exists():
                parser.error('missing input --'+k)
        if args.jobs <= 0 or args.out.exists():
            parser.error('use a new output directory and a positive worker count')
        reproduce(args)
