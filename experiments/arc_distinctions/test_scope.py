"""Regression probes for conditional edits, based on the b6afb2da training example."""

import unittest

import numpy as np

from guard import protect
from induce import execute, learn
from run import check_locks
from veto import preserve


def rectangles(boxes):
    """Construct inputs and expected corner, edge and interior labels independently."""
    grid = np.zeros((10, 10), dtype=int)
    target = grid.copy()
    for r, c, h, w in boxes:
        grid[r:r+h, c:c+w] = 5
        region = target[r:r+h, c:c+w]
        region[:] = 4
        region[1:-1, 1:-1] = 2
        region[[0, 0, -1, -1], [0, -1, 0, -1]] = 1
    return grid.tolist(), target.tolist()


class ConditionalEdits(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.x, cls.y = rectangles([(0, 0, 5, 6), (6, 4, 4, 6)])
        cls.query, cls.expected = rectangles([(2, 1, 4, 4), (5, 6, 5, 4)])
        cls.demos = [{"input": cls.x, "output": cls.y}]
        _, audit = learn(cls.demos, cls.query, ["full"])["full"]
        cls.program = audit["program"]

    def predict(self, grid):
        pred = execute(self.program, grid)
        return pred, protect(self.demos, grid, pred), preserve(self.demos, grid, pred)

    def test_fixed_program_on_training_pairs(self):
        self.assertEqual(self.predict(self.x), (self.y, self.y, self.y))
        self.assertEqual(self.predict(self.query), (self.expected, self.query, self.expected))

    def test_padding_and_recoloring(self):
        # These probes check differences between programs, without assigning new labels.
        recolored = np.where(np.asarray(self.x) == 5, 3, 0).tolist()
        self.assertEqual(self.predict(recolored), (self.y, self.y, self.y))
        for pad in [((0, 1), (0, 0)), ((1, 0), (0, 0)), ((0, 0), (0, 1)), ((0, 0), (1, 0))]:
            with self.subTest(pad=pad):
                padded = np.pad(self.x, pad).tolist()
                original = np.pad(self.y, pad).tolist()
                self.assertEqual(self.predict(padded), (original, padded, original))
                both = np.pad(recolored, pad).tolist()
                self.assertEqual(self.predict(both), (original, both, both))


class FrozenStudy(unittest.TestCase):
    def test_protocol_and_source_locks(self):
        check_locks()
