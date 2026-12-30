"""Finite observations can split an alias. Never erase its members."""

from __future__ import annotations

from collections.abc import Hashable, Iterable
from dataclasses import dataclass


@dataclass(frozen=True)
class Partition:
    """The first member represents a block. Indices preserve original priority."""

    size: int
    blocks: tuple[tuple[int, ...], ...]

    @classmethod
    def start(cls, size: int) -> Partition:
        if size < 0:
            raise ValueError("negative size")
        return cls(size, (tuple(range(size)),) if size else ())

    @property
    def representatives(self) -> tuple[int, ...]:
        return tuple(block[0] for block in self.blocks)

    @property
    def unresolved(self) -> int:
        """Number of unordered pairs still indistinguishable."""
        return sum(len(b) * (len(b) - 1) // 2 for b in self.blocks)

    def observe(self, column: Iterable[Hashable]) -> Partition:
        values = tuple(column)
        if len(values) != self.size:
            raise ValueError("one observation required per member, including aliases")
        children = []
        for block in self.blocks:
            groups = {}
            for i in block:
                groups.setdefault(values[i], []).append(i)
            children.extend(tuple(group) for group in groups.values())
        return Partition(self.size, tuple(sorted(children, key=lambda b: b[0])))

    def best_probe(self, probes):
        """Pick the first maximum at equal cost. This does not execute a probe."""
        best_name, best = None, self
        for name, column in probes:
            candidate = self.observe(column)
            if candidate.unresolved < best.unresolved:
                best_name, best = name, candidate
        return best_name, best
