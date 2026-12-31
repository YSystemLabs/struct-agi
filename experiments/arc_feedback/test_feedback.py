"""Run from experiments/arc_feedback with python3 -m unittest -v."""
import random
import tempfile
import unittest
from pathlib import Path

import numpy as np
from common import seal, unseal, signs, check_code
from explain import Belief, weights_for
from interface import Session, check
from scenes import split_points, response
from world import Learner, View, difference
from fork import contrast, guarded, family
from factors import rewrite
from value import choose
from grid import initial, question
from local import Field

RIGHT = (4, -1, -1)


def frame(y=10, x=10):
    arr = np.zeros((64, 64), dtype=np.uint8)
    arr[y:y+2, x:x+2] = 3
    return arr


def obs(x):
    return x, (4, 6), 0, 'NOT_FINISHED'


class Integrity(unittest.TestCase):
    def test_locks(self):
        for stage in ('setup', 'grid-plan', 'f1', 'f2', 'f3', 'f4', 'f5', 'f6', 'f6b', 'f6c', 'f7'):
            check_code(stage)

    def test_seal(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d)/'log.json'
            seal(p, [5])
            self.assertEqual(unseal(p), [5])
            with self.assertRaises(FileExistsError):
                seal(p, [6])
            p.write_text('[4]')
            with self.assertRaises(ValueError):
                unseal(p)
            with self.assertRaises(ValueError):
                check(p, '0'*40)

    def test_paired_signs(self):
        data = signs([1]*11+[0]*6)
        self.assertEqual(data['tie'], 6)
        self.assertEqual(data['p'], 2/2048)
        self.assertEqual(signs([0, 0])['p'], 1)
        self.assertEqual(family('mm04'), 'mm')
        self.assertEqual(family('maze'), 'maze')

    def test_invalid_actions(self):
        api = object.__new__(Session)
        api.obs = obs(frame())
        for a in [(5, -1, -1), (4, 3, 0), (6, 64, 0), (6, 0, -1)]:
            with self.assertRaises(ValueError):
                api.step(a)

    def test_status_is_part_of_response(self):
        x = frame()
        self.assertNotEqual(response(obs(x)), response((x, (), 1, 'NOT_FINISHED')))
        self.assertNotEqual(response(obs(x)), response((x, (), 0, 'WIN')))
        self.assertEqual(response(obs(x)), response((x, (), 0, 'NOT_FINISHED')))


class Selection(unittest.TestCase):
    def test_distinct_candidates(self):
        p, h = split_points(frame(), random.Random(91))
        self.assertEqual((len(p), len(h), len(set(p+h))), (64, 64, 128))
        self.assertEqual([p, h], split_points(frame(), random.Random(91)))

    def test_opaque_labels(self):
        x = frame()
        pool, h = split_points(x, random.Random(91))
        a = choose(x, pool[:28], ['a', 'a', 'b', 'c'])
        b = choose(x, pool[:28], ['d', 'd', 'z', 'q'])
        self.assertEqual(a, b)
        self.assertTrue(all(4 <= i < 28 for i in a.values()))
        self.assertEqual(a['blind'], choose(x, pool[:28], ['a']*4)['blind'])
        guess = Belief(x, pool+h).predict([0, 1], ['a', 'b'], list(range(64, 128)), True)
        self.assertLessEqual(set(guess), {'a', 'b'})

    def test_contradiction(self):
        kernels = np.stack((np.ones((2, 2)), np.eye(2)))
        prior = np.array([.5, .5])
        self.assertLess(weights_for(kernels, prior, [1, 2], True)[0], .5)
        self.assertGreater(weights_for(kernels, prior, [1, 1], True)[0], .5)
        self.assertEqual(weights_for(kernels, prior, [1, 2], False)[0], .5)

    def test_grid_selection_has_no_target_label(self):
        q = [[0, 1], [1, 0]]
        other = [[1, 0], [0, 0]]
        self.assertIn(initial([q, other], q)[0]['contrast'], (0, 1))
        choice, _, _ = question(dict(input=q, output=q), [other, q], other)
        self.assertIn(choice['contrast'], (0, 1))


class ConditionalField(unittest.TestCase):
    @staticmethod
    def samples():
        cases = []
        for x, y in [(10, 3), (44, 30), (5, 55), (32, 20)]:
            screen = np.zeros((64, 64), dtype=np.uint8)
            outcome = screen.copy()
            outcome[y, x+1] = 6
            cases.append((screen, (6, x, y), outcome))
        return cases

    def test_aligned_observations(self):
        x = np.zeros((64, 64), dtype=np.uint8)
        z = Field(self.samples()).apply(x, (6, 40, 48))
        self.assertEqual(int(z[48, 41]), 6)
        self.assertEqual(np.count_nonzero(z), 1)
        self.assertEqual(np.count_nonzero(x), 0)
        self.assertEqual(int(Field(self.samples(), True).apply(x, (6, 40, 48))[48, 41]), 0)

    def test_incomplete_support(self):
        x = np.zeros((64, 64), dtype=np.uint8)
        y = Field(self.samples()[:1]).apply(x, (6, 2, 2))
        np.testing.assert_array_equal(x, y)
        field = Field(self.samples())
        self.assertEqual(field.apply(x, (6, 63, 63)).sum(), 0)

    def test_counterexamples_prevent_write(self):
        history = self.samples()
        for x, a, y in history[:2]:
            y[:] = x
        result = Field(history).apply(history[0][0], (6, 40, 48))
        self.assertEqual(np.count_nonzero(result), 0)


class Rewrite(unittest.TestCase):
    def test_translated_event(self):
        model = Learner()
        for y, x in [(11, 2), (15, 17), (41, 5)]:
            q = View(obs(frame(y, x)))
            model.update(q, RIGHT, obs(frame(y, x+2)), model.candidates(q, RIGHT))
        current = frame(30, 42)
        q = View(obs(current))
        r = model.past[4][0]
        z = rewrite(model, q, RIGHT, r, 'full')
        np.testing.assert_array_equal(z[0], frame(30, 44))
        np.testing.assert_array_equal(z[0], model.candidates(q, RIGHT)['relative'][0])
        self.assertFalse(np.array_equal(guarded(model, q, RIGHT, r, 'origin')[0], z[0]))
        np.testing.assert_array_equal(current, frame(30, 42))

    def test_guard_is_group_specific(self):
        x = frame()
        z = x.copy()
        z[x == 3] = 5
        q = View(obs(x))
        model = Learner()
        model.update(q, RIGHT, obs(z), model.candidates(q, RIGHT))
        broken = frame(30, 30)
        broken[31, 31] = 4
        updated = View(obs(broken))
        r = model.past[4][0]
        self.assertEqual(np.sum(rewrite(model, updated, RIGHT, r, 'full')[0] == 5), 0)
        self.assertEqual(np.sum(rewrite(model, updated, RIGHT, r, 'loose')[0] == 5), 3)
        self.assertEqual(np.sum(rewrite(model, updated, RIGHT, r, 'free')[0] == 5), 4)

    def test_contrast(self):
        a = np.zeros((64, 64), dtype=np.uint8)
        b = a.copy()
        b[3, 2] = 15
        v = contrast(a, b)
        self.assertNotEqual(v, contrast(b, a))
        self.assertNotEqual(v, contrast(a, a))
        a[0, :] = b[0, :] = 12
        self.assertEqual(v, contrast(a, b))
        self.assertEqual(contrast(a, a), contrast(b, b))

    def test_click_coordinates(self):
        q = View(obs(frame(11, 41)))
        a = (6, 41, 11)
        changes = difference(q, a, obs(np.zeros_like(q.x)))
        offsets = changes.shapes[(48, 4)][-2]
        np.testing.assert_array_equal(np.frombuffer(offsets, np.int8).reshape(-1, 2),
                                      [[0, 0], [0, 1], [1, 0], [1, 1]])


if __name__ == '__main__':
    unittest.main()
