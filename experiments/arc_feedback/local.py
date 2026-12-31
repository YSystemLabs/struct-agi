"""Estimate one conditional pixel rewrite per displacement from a click."""
import numpy as np


class Field:
    def __init__(self, observations, permute=False):
        n = len(observations)
        self.n = n
        self.rules = np.full((127, 127, 16), -1, dtype=np.int16)
        if n < 2:
            return
        counts = np.zeros((127, 127, 16, 16), dtype=np.int16)
        yi, xi = np.indices((64, 64))
        for j, (x, action, y) in enumerate(observations):
            if permute:
                action = observations[(j+n//2) % n][1]
            _, col, row = action
            counts[yi+63-row, xi+63-col, x, y] += 1
        given = counts.sum(axis=-1)
        mode = counts.argmax(axis=-1)
        good = (given >= 2) & (5*counts.max(axis=-1) >= 3*given)
        unconditional = counts.sum(axis=2)
        coverage = unconditional.sum(axis=-1)
        changed = unconditional - np.diagonal(counts, axis1=2, axis2=3)
        popular = unconditional.argmax(axis=-1)
        support = np.take_along_axis(changed, popular[..., None], axis=-1)[..., 0]
        backed = ((coverage >= 3) & (coverage*3 >= n) & (support >= 2)
                  & (5*unconditional.max(axis=-1) >= 3*coverage))
        fallback = (given < 2) & backed[..., None]
        self.rules = np.where(good, mode, np.where(fallback, popular[..., None], -1)).astype(np.int16)

    def apply(self, x, action, base=None):
        token, col, row = action
        if token != 6:
            raise ValueError('requires a click')
        yi, xi = np.indices(x.shape)
        v = self.rules[yi+63-row, xi+63-col, x]
        mask = (v >= 0) & (v != x)
        return np.where(mask, v, x if base is None else base).astype(np.uint8)
