"""No external data needed. Invoke with python3 -m unittest discover -s . -v."""
from collections import Counter
from itertools import product
from pathlib import Path
import random
import tempfile
import unittest

from discover import discover
from explore import residual
from language import (ATOMS, BASE, COMPOSITES, SPACE, Demonstrations, Image, Rule,
                      Term, components, frozen)
from make_control import draw, properties
from predict import predict, schedules, solve
from prepare_arc import DEV, EXCLUDED, digest, eligible, split, strict_crop
from reference import TARGET
from run import check_protocol, verify
from score import judge, result, score


def pair(grid, target):
    return dict(input=grid, output=target)


def example():
    return pair([[1, 0, 2, 2]], [[2, 2]])


def empty_library():
    return {"terms": [], "programs": []}


class GrammarTest(unittest.TestCase):
    def test_unique_search_space(self):
        self.assertEqual((len(ATOMS), len(COMPOSITES), len(SPACE)), (10, 135, 870))
        self.assertEqual(len({p.name for p in SPACE}), 870)
        self.assertNotIn(TARGET, ATOMS)
        self.assertEqual(sum(t.name == TARGET for t in COMPOSITES), 1)

    def test_signed_expression_against_independent_count(self):
        target = next(t for t in COMPOSITES if t.name == TARGET)
        for cells in product(range(1, 4), repeat=5):
            region = Image([cells]).view("zero").regions[0]
            self.assertEqual(-target.run(region.values), properties([cells])["offmode"])

    def test_nonzero_background(self):
        g = [[2, 0, 2], [2, 1, 2]]
        pieces = list(components(g, 2))
        self.assertEqual(set(pieces[0]), {(0, 1), (1, 1)})
        self.assertEqual(Image(g).view("top1").regions[0].crop, ((0,), (1,)))

    def test_tie_abstains_even_for_identical_crops(self):
        self.assertIsNone(Image([[2, 0, 2]]).view("zero").apply(BASE[0]))
        self.assertIsNone(Image([[0]]).view("zero").apply(BASE[0]))

    def test_bbox_preserves_holes(self):
        g = [[3, 3, 3], [3, 0, 3], [3, 3, 3]]
        self.assertEqual(Image(g).view("zero").regions[0].crop, frozen(g))

    def test_all_demos_required(self):
        t = Demonstrations([example(), pair([[1, 1, 0, 2]], [[2]])])
        self.assertFalse(t.fits(Rule(Term("sum(color)"), "zero", "max")))

    def test_grammar_is_independent_of_all_labels(self):
        src = (Path(__file__).parent / "language.py").read_text()
        for forbidden in ("offmode", "nonmodal", TARGET, "make_control", "reference"):
            self.assertNotIn(forbidden, src)


class IsolationTest(unittest.TestCase):
    def test_crop_gate(self):
        self.assertTrue(eligible([example()]))
        self.assertFalse(eligible([]))
        self.assertFalse(strict_crop(pair([[2]], [[2]])))
        self.assertFalse(strict_crop(pair([[2, 0, 2]], [[2, 2]])))

    def test_mutating_hidden_answer_cannot_change_prompts_or_library(self):
        bank = {k: [example(), example()] for k in DEV | EXCLUDED}
        for i in range(1000-len(bank)):
            bank[str(i)] = [example(), example()]
        dev, x, answers, _ = split(bank)
        self.assertFalse(x.keys() & (DEV | EXCLUDED))
        bank["0"][-1] = pair([[1, 0, 2, 2]], [[9, 9, 9, 9, 9]])
        dev2, y, other, _ = split(bank)
        self.assertEqual((dev, x), (dev2, y))
        self.assertNotEqual(answers, other)

    def test_unknown_discovery_id_blocked(self):
        with self.assertRaises(ValueError):
            discover({"future": [example()]})

    def test_target_field_is_rejected(self):
        with self.assertRaises(ValueError):
            predict({"k": {"demos": [example()], "query": [[1]], "answer": 1}},
                    empty_library())

    def test_renaming_query_does_not_change_outputs(self):
        case = dict(demos=[example()], query=[[5, 5, 0, 2]])
        a = predict({"a": case, "b": case}, empty_library())
        self.assertEqual(a["rows"]["a"], a["rows"]["b"])

    def test_all_transfer_arms_are_permutations(self):
        lib = {"terms": [TARGET], "programs": [SPACE[-1].name]}
        arms = schedules(lib)
        self.assertEqual(arms["ablation"], SPACE)
        for k, v in arms.items():
            self.assertEqual(set(v), set(BASE if k == "basic" else SPACE))
            self.assertEqual(len(v), len(set(v)))

    def test_memoization_preserves_first_executable(self):
        rng = random.Random(12)
        for _ in range(5):
            ex, _ = draw(rng, "area", "max")
            test, _ = draw(rng, "area", "max")
            candidates = schedules({"terms": [TARGET], "programs": []})
            combined = solve([ex], test["input"], candidates)
            for k in ("concept", "cold", "program"):
                isolated = solve([ex], test["input"], {k: candidates[k]})
                self.assertEqual(combined[k], isolated[k])


class AuditTest(unittest.TestCase):
    def test_wrong_early_guess_and_timeout_cost_the_same(self):
        miss = result([2, "r", "wrong"], "right", 78, 870)
        timeout = result([79, "r", "right"], "right", 78, 870)
        self.assertEqual((miss["cost"], timeout["cost"]), (79, 79))
        self.assertEqual(result(None, "x", 78, 60)["trials"], 60)
        self.assertTrue(result([78, "r", "right"], "right", 78, 870)["hit"])

    def test_mismatched_labels_and_priority_file_rejected(self):
        sealed = predict({}, empty_library())
        with self.assertRaises(ValueError):
            score(sealed, {"z": [[1]]}, empty_library())
        with self.assertRaises(ValueError):
            score(sealed, {}, {"terms": [TARGET], "programs": []})

    def test_marginal_coverage_does_not_double_count_existing_hits(self):
        support = {t.name: [] for t in COMPOSITES}
        support[ATOMS[0]] = ["a", "b", "c"]
        support[COMPOSITES[0].name] = ["a", "b", "c"]
        support[COMPOSITES[-1].name] = ["c", "d"]
        lib = {"term_support": support}
        self.assertEqual(residual(lib)["steps"],
                         [dict(name=COMPOSITES[-1].name, added=["d"])])
        self.assertEqual(residual(lib, "d")["steps"], [])

    def test_decision_requires_both_controls(self):
        row = {"gained": [], "lost": [], "cost_drop": .11}
        report = {"paired": {"cold": row, "program": dict(row, cost_drop=.09)},
                  "by_arm": {"concept": {"n": 33}}}
        self.assertEqual(judge(report)["outcome"], "insufficient")
        report["paired"]["program"]["cost_drop"] = .10
        self.assertEqual(judge(report)["outcome"], "pass")

    def test_protocol_and_artifact_mismatch(self):
        check_protocol()
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.json"
            path.write_text("[]")
            with self.assertRaises(ValueError):
                verify(path, digest([1]))


if __name__ == "__main__":
    unittest.main()
