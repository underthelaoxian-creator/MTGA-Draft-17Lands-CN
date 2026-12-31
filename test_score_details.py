"""CN-6 checks for the read-only recommendation panel (no live dataset needed)."""
import unittest
from unittest.mock import Mock, patch

from src.advisor.engine import DraftAdvisor
from src.advisor.schema import Recommendation
from src.ui.score_details import score_steps


def card(name, wr=55, cost="{W}", **pair):
    return dict(name=name, mana_cost=cost, colors=["W"], types=["Creature"],
                deck_colors={"All Decks": {"gihwr": wr}, "WU": pair})


class TestScoreDetails(unittest.TestCase):
    def setUp(self):
        metrics = Mock()
        metrics.get_metrics.return_value = (55, 4)
        self.advisor = DraftAdvisor(metrics, [])
        self.advisor.main_archetype = "WU"
        self.advisor.main_colors = ["W", "U"]

    def evaluate(self, cards, values=None, pack=2):
        with patch.object(self.advisor, "_deck_values", return_value=values or {}) as calc:
            recs = self.advisor.evaluate_pack(cards, 4, pack)
            self.assertEqual(len(recs), len(cards))
            calls = calc.call_count
            for r in recs:
                before = r.model_dump()
                steps = score_steps(r)
                self.assertEqual(steps[-1].amount, f"{r.contextual_score:.1f}")
                self.assertEqual(r.model_dump(), before)
                self.assertNotIn("score_trace", before)
            self.assertEqual(calc.call_count, calls)
            return {r.card_name: r for r in recs}

    def test_sample_weight_and_legacy_count(self):
        for sample in (dict(samples=1000), dict(samples=None, gih=1000)):
            c = card("A", gihwr=61, **sample)
            r = self.evaluate([c])["A"]
            steps = score_steps(r)
            self.assertEqual(steps[0].amount, "50.00")
            self.assertEqual(steps[1].amount, "+11.25")
            self.assertIn("50.0%", steps[1].reason)
            self.assertIn("58.00%", steps[1].reason)
            c["deck_colors"]["WU"].clear()
            self.assertEqual(score_steps(r), steps)

    def test_unknown_count_does_not_mean_zero(self):
        for stats, rate in [({}, 61), ({"samples": 0}, 55)]:
            r = self.evaluate([card("A", gihwr=61, **stats)])["A"]
            self.assertEqual(r.score_trace.used_rate, rate)
            self.assertIn("样本量未知" if not stats else "0 局", score_steps(r)[1].reason)

    def test_estimated_missing_and_pair_only(self):
        est = card("A", None)
        est["deck_colors"]["All Decks"]["gihwr_estimate"] = 55.4
        out = self.evaluate([est, card("B", None), card("C", None, gihwr=59, samples=100)])
        self.assertIn("估算", score_steps(out["A"])[0].reason)
        self.assertIn("没有实测", score_steps(out["B"])[0].reason)
        self.assertEqual(out["B"].base_points, 0)
        self.assertIn("直接采用", score_steps(out["C"])[1].reason)

    def test_actual_penalty_includes_bonus_and_pair_before_rounding(self):
        r = self.evaluate([card("A", 59, "{R}", gihwr=62, samples=1000), card("B", 51)])["A"]
        self.assertEqual(r.power_bonus, 10)
        self.assertEqual(r.cast_factor, .3)
        self.assertEqual(r.score_trace.initial, round((70.625+10)*.3, 1))
        self.assertEqual(score_steps(r)[3].amount, "-56.44")

    def test_z_threshold_uses_unrounded_value(self):
        r = self.evaluate([card("A", 56.92), card("B", 49.4), card("C", 58.5)])["A"]
        self.assertEqual(r.z_score, .50)
        self.assertEqual(r.power_bonus, 0)
        # A displayed z of 0.50 can still be slightly above the strict cutoff.
        r = self.evaluate([card("A", 56.93), card("B", 49.4), card("C", 58.5)])["A"]
        self.assertEqual(r.z_score, .50)
        self.assertGreater(r.score_trace.z, .50)
        self.assertGreater(r.power_bonus, 5)

    def test_excluded_and_basic(self):
        basic = card("Island", 62)
        r = self.evaluate([basic])["Island"]
        self.assertIn("仅此一张", score_steps(r)[0].reason)
        self.assertEqual(r.score_trace.initial, 0)
        cards = [basic, card("B", 59, "{R}{R}"), card("C")]
        out = self.evaluate(cards, {"Island": 9, "B": 5, "C": 2})
        self.assertIn("基本地", score_steps(out["Island"])[-2].reason)
        self.assertIn("排除", score_steps(out["B"])[-2].reason)
        self.assertEqual(out["B"].cast_factor, .01)
        self.assertIn("不足两种", score_steps(out["C"])[-2].reason)

    def test_pack_one_hybrid_missing_cost_and_fixing(self):
        c = card("A", cost="{R}{R}")
        self.assertIn("第 1 包", score_steps(self.evaluate([c], pack=1)["A"])[3].reason)
        self.advisor.pool_metrics["fixing_count"] = 2
        self.assertEqual(self.evaluate([c])["A"].cast_factor, .3)
        c["mana_cost"] = "{W/R}{R/P}"
        self.assertEqual(self.evaluate([c])["A"].cast_factor, 1)
        c.update(mana_cost="", colors=["B", "R"])
        self.assertIn("估计", score_steps(self.evaluate([c])["A"])[3].reason)

    def test_negative_values_are_zero_even_when_all_deltas_are_negative(self):
        cards = [card("A"), card("B"), card("B")]
        out = self.evaluate(cards, {"A": -.2, "B": -.4})
        for r in out.values():
            self.assertEqual(r.score_trace.deck_value, 0)
            self.assertEqual(r.deck_shift, 0)
            self.assertIn("按 0", score_steps(r)[5].reason)
            self.assertIn("完全相同", score_steps(r)[5].reason)

    def test_floor_precedes_comparison_without_changing_raw_trace(self):
        cards = [card("A"), card("B"), card("B")]
        out = self.evaluate(cards, {"A": .2, "B": -.4})
        self.assertEqual(out["B"].score_trace.raw_deck_value, -.4)
        self.assertEqual(out["B"].score_trace.deck_value, 0)
        self.assertAlmostEqual(out["B"].score_trace.deck_mean, .1)
        self.assertAlmostEqual(out["B"].deck_shift, -1)
        self.assertIn("低于", score_steps(out["B"])[5].reason)
        self.assertAlmostEqual(out["A"].deck_shift, 1)
        self.assertIn("高于", score_steps(out["A"])[5].reason)
        self.assertIn("初分相同", score_steps(out["A"])[5].reason)
        self.assertEqual(out["A"].score_trace.deck_count, 2)

    def test_no_clamp_after_deck_shift(self):
        out = self.evaluate([card("A", 67), card("B", 43)], {"A": .8, "B": -.2})
        self.assertGreater(out["A"].contextual_score, 100)
        self.assertLess(out["B"].contextual_score, 0)
        self.assertIn("上限", score_steps(out["A"])[-1].reason)
        self.assertIn("为负", score_steps(out["B"])[-1].reason)

    def test_missing_invalid_equal_and_failed_deck_values(self):
        cards = [card("A"), card("B"), card("C")]
        for vals, expected in [({"A": 1, "B": 1}, "完全相同"),
                               ({"A": 1, "B": float("nan")}, "不足两项"),
                               ({"A": 1, "B": 2}, "缺少有效增量")]:
            r = self.evaluate(cards, vals)["C"]
            self.assertEqual(r.deck_shift, 0)
            self.assertIn(expected, score_steps(r)[5].reason)
        with patch.object(self.advisor, "_deck_values", side_effect=RuntimeError), self.assertLogs(level="WARNING"):
            r = self.advisor.evaluate_pack(cards, 1)[0]
        self.assertIn("失败", score_steps(r)[5].reason)

    def test_no_trace_never_invents_intermediates(self):
        r = Recommendation(card_name="A", contextual_score=48.7, z_score=0, wheel_chance=0, reasoning=[])
        self.assertEqual(len(score_steps(r)), 1)
        self.assertIn("没有计算记录", score_steps(r)[0].reason)
