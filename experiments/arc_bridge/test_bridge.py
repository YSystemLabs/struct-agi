import json
import random
import tempfile
import unittest
from pathlib import Path

from arc2 import (B, HYPOTHESES, MULTI, RAW, Example, Image, choose,
                  crop, fit, m, predict, signatures, tpl)
from arc3 import Observation, Online, effect, replay, run, token
from control import Feedback, period, play, proposals
from rewrite import Partition


class TestRewrite(unittest.TestCase):
    def test_refine_and_rollback(self):
        first = Partition.start(4).observe([0, 0, 1, 0])
        name, second = first.best_probe([("weak", [0, 0, 0, 0]),
                                         ("strong", [0, 1, 1, 2])])
        self.assertEqual(name, "strong")
        self.assertEqual(second.representatives, (0, 1, 2, 3))
        self.assertEqual(first.representatives, (0, 2))
        self.assertEqual(first.unresolved, 3)
        self.assertEqual(first.best_probe([]), (None, first))
        self.assertEqual(Partition.start(0).observe([]).blocks, ())
        with self.assertRaises(ValueError):
            first.observe([1, 2])

    def test_different_pasts_never_merge(self):
        table = Partition.start(3).observe([0, 1, 0]).observe([1, 1, 1])
        self.assertEqual(table.blocks, ((0, 2), (1,)))


class TestArc2(unittest.TestCase):
    def test_control_and_split(self):
        image = Image([[0, 0, 0, 0], [0, 1, 1, 0], [0, 0, 0, 0]])
        raw = HYPOTHESES[RAW][0]
        self.assertEqual(len(image.parts(raw, False)[1]), 2)
        self.assertEqual(len(image.parts(raw, True)[1]), 1)
        for h in HYPOTHESES[MULTI]:
            if h.bg_mode == raw.bg_mode:
                self.assertEqual(image.parts(h, True), image.parts(raw, True))

    def test_sparse_signatures_match_dense(self):
        rng = random.Random(123)
        for _ in range(12):
            grid = [[rng.randrange(4) for _ in range(7)] for _ in range(8)]
            for method in (RAW, MULTI):
                h = rng.choice(HYPOTHESES[method])
                ctx = m.build_pair_context(0, grid, [], h, B)
                expected = {o.id: m._relation_signature(ctx, o) for o in ctx.plan.objects}
                self.assertEqual(signatures(ctx.plan.objects), expected)
                image = Image(grid)
                objects = image.view(h, False).plan.objects
                ctx.plan = m.SegmentationPlan("unmerged", method, objects,
                                               m._augment_relations(objects))
                ctx.relation_signature_cache.clear()
                expected = {o.id: m._relation_signature(ctx, o) for o in objects}
                self.assertEqual(signatures(objects), expected)

    def test_frozen_ranking_and_prediction(self):
        pairs = [dict(input=[[0, 1, 1], [0, 0, 0]], output=[[1, 1]]),
                 dict(input=[[2, 2, 0], [0, 0, 0]], output=[[2, 2]])]
        train = [Example(Image(p["input"]), p["output"]) for p in pairs]
        for method in (RAW, MULTI):
            frozen, _ = tpl.search_method_candidates(pairs, HYPOTHESES[method], B)
            programs = fit(train, method, True)
            self.assertTrue(programs)
            self.assertEqual([(p.h, p.key.selector, p.key.template, p.key.render, p.key.params)
                              for p in programs],
                             [(c.hypothesis, c.selector, c.template, c.render, c.params)
                              for c in frozen])
        attempts, log = choose(train, Image(pairs[0]["input"]))
        self.assertTrue(attempts["extend"][0][0])
        self.assertIsNone(log["rule"])
        self.assertEqual(attempts["extend"], attempts["multi"])
        self.assertTrue(all(len(v) <= 2 for v in attempts.values()))

    def test_multicolor_unique_and_tie(self):
        grid = [[4, 4, 2, 4, 1], [4, 4, 2, 4, 4]]
        rules = dict(crop.proposals(grid))
        self.assertEqual(rules["top2/cc4/max(colors)/crop"], ((4, 1), (4, 4)))
        self.assertNotIn("top2/cc4/max(area)/crop", rules)
        # A made-up output cannot be learned by a lookup table.
        ex = Example(Image(grid), [[8, 8]])
        self.assertEqual(crop.synthesize([ex], Image(grid)), ([], None, 0))

    def test_inference_no_label(self):
        grid = [[4, 4, 2, 4, 1], [4, 4, 2, 4, 4]]
        pairs = [dict(input=grid, output=[[4, 1], [4, 4]])]
        query = [row[::-1] for row in grid]
        pred = predict(pairs, query)
        self.assertIn([[1, 4], [4, 4]], pred["outputs"])
        self.assertIsNotNone(pred["fallback_rule"])

    def test_no_ghost_candidate(self):
        train = [Example(Image([[0, 1], [0, 0]]), [[8, 8], [8, 8]])]
        attempts, _ = choose(train, Image([[0, 2], [0, 0]]))
        self.assertTrue(all(not v for v in attempts.values()))


class TestArc3(unittest.TestCase):
    def test_effect_and_action_payload(self):
        old = Observation(((1, 0), (0, 0)), 0, "NOT_FINISHED", (1, 2))
        new = Observation(((0, 1), (0, 0)), 1, "WIN", ())
        self.assertEqual(effect(old, new), (1, "WIN", (((0, 1), 1), ((1, 0), 1))))
        self.assertNotEqual(token({"id": "ACTION6", "data": {"x": 2, "y": 3}}),
                            token({"id": 6, "data": {"x": 1, "y": 3}}))
        with self.assertRaises(ValueError):
            token({"id": 6, "data": {"x": 100, "y": 0}})

    def test_prefix_only_and_equivalence_to_all_experts(self):
        model = Online(warmup=1)
        for i in range(24):
            obs = Observation(((i % 2, 0), (0, 0)), i // 8, "NOT_FINISHED", (1, 2))
            ticket = model.ticket(obs, (i % 2 + 1, "{}"))
            self.assertEqual(ticket, model.ticket(obs, (i % 2 + 1, "{}")))
            self.assertEqual(model.steps, i)
            self.assertEqual(ticket[2], model.best(range(len(model.names))))
            model.learn(ticket, (0, "NOT_FINISHED", ((i % 2, 1),)))
        self.assertEqual(len(model.frozen), 1)
        self.assertGreater(len(model.groups.blocks), 1)

    def test_jsonl_reset_last_frame_and_duplicates(self):
        def record(action, value):
            return json.dumps(dict(data=dict(game_id="example", state="NOT_FINISHED",
                  frame=[[[9]], [[value]*64 for _ in range(64)]], levels_completed=0,
                  available_actions=[1], action_input={"id": action}))) + "\n"
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "test.jsonl"
            p.write_text(record("RESET", 0) + record("ACTION1", 0) +
                         record("RESET", 1) + record("ACTION1", 1))
            stats = replay(p)["stats"]
            self.assertEqual((stats["steps"], stats["resets"], stats["reversible"]),
                             (2, 2, 2))
            with self.assertRaises(ValueError):
                run([p, p])
            p.write_text(record("ACTION1", 0))
            with self.assertRaises(ValueError):
                replay(p)

    def test_only_globally_periodic_words_are_pruned(self):
        words = list(proposals([1, 2], (), set()))
        self.assertIn((1, 2, 1), words)
        self.assertNotIn((1, 1), words)

    def test_rollback_on_rule_change(self):
        self.assertEqual(period([1, 2, 1, 2, 1]), (1, 2))
        events = iter([Feedback(0, "NOT_FINISHED", (1, 2)),
                       Feedback(1, "NOT_FINISHED", (1, 2)),
                       Feedback(1, "GAME_OVER", (1, 2)),
                       Feedback(1, "NOT_FINISHED", (1, 2)),
                       Feedback(2, "WIN", ())])
        actions = []

        def step(a):
            actions.append(a)
            return next(events)

        result = play(step, [False, False])
        self.assertTrue(result["won"])
        self.assertEqual(actions, [0, 1, 1, 0, 2])
        self.assertEqual(result["revocations"], 1)

    def test_budget_includes_resets(self):
        def feedback(a):
            return Feedback(0, "GAME_OVER" if a else "NOT_FINISHED", (1, 2))
        self.assertEqual(play(feedback, [False], budget=3)["calls"], 3)


if __name__ == "__main__":
    unittest.main()
