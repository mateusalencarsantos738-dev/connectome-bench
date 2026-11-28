import json
import unittest
from pathlib import Path

from src.agents.observation import build_observation
from src.agents.reactive import ReactiveAgent, mulberry32

GOLDEN = json.loads((Path(__file__).parent / "data" / "reactive_golden.json").read_text(encoding="utf-8"))


def play(agent, sequence, tick_ms):
    """Mirror of the JavaScript runner: fixed ticks, stable order by atMs."""
    spec = agent.observation_spec
    actions = []
    t = 0
    while t <= sequence["durationMs"]:
        observation = build_observation(sequence, t, lookahead_ms=spec["lookaheadMs"], past_ms=spec["pastMs"], tick_ms=tick_ms)
        actions.extend(agent.decide(observation))
        t += tick_ms
    return sorted(actions, key=lambda action: action["atMs"])  # sorted() is stable, like the runner's insertion


class GoldenTests(unittest.TestCase):
    def test_python_agent_matches_the_javascript_agent_exactly(self):
        for index, case in enumerate(GOLDEN["cases"]):
            with self.subTest(case=index, options=case["options"]):
                agent = ReactiveAgent(**case["options"])
                self.assertEqual(agent.params, case["params"])
                self.assertEqual(play(agent, GOLDEN["sequences"][case["sequence"]], GOLDEN["tickMs"]), case["actions"])

    def test_reset_replays_the_same_run(self):
        case = GOLDEN["cases"][0]
        agent = ReactiveAgent(**case["options"])
        first = play(agent, GOLDEN["sequences"][case["sequence"]], GOLDEN["tickMs"])
        agent.reset()
        self.assertEqual(play(agent, GOLDEN["sequences"][case["sequence"]], GOLDEN["tickMs"]), first)

    def test_reset_with_a_new_seed_changes_the_run_and_the_label(self):
        agent = ReactiveAgent(seed=1)
        sequence = GOLDEN["sequences"]["demo20"]
        first = play(agent, sequence, 10)
        agent.reset(seed=2)
        self.assertNotEqual(play(agent, sequence, 10), first)
        self.assertIn("semente 2", agent.label)
        self.assertNotIn("neural", agent.label.lower())

    def test_the_agent_only_uses_the_observation_window(self):
        sequence = {"durationMs": 4000, "events": [{"eventId": "n1", "channel": "E1", "timestampMs": 3000}]}
        for seed in range(40):
            agent = ReactiveAgent(seed=seed, timingJitterMs=300, skipRate=0, wrongRate=0)
            actions = play(agent, sequence, 10)
            self.assertEqual(len(actions), 1)
            self.assertGreaterEqual(actions[0]["atMs"], 3000 - 600 + 50, f"seed {seed}")

    def test_parameter_validation(self):
        for bad in ({"seed": -1}, {"seed": 1.5}, {"seed": True}, {"lookaheadMs": 50}, {"reactionMs": 5000}, {"wrongRate": 2},
                    {"wrongRate": 0.6, "skipRate": 0.6}, {"unknown": 1}, {"tickMs": 10}, {"reactionMs": float("nan")}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                ReactiveAgent(**bad)
        with self.assertRaises(ValueError):
            ReactiveAgent().reset(seed=-5)

    def test_extreme_rates(self):
        sequence = GOLDEN["sequences"]["demo20"]
        self.assertEqual(play(ReactiveAgent(skipRate=1, wrongRate=0), sequence, 10), [])
        for seed in range(20):
            one = {"durationMs": 4000, "events": [{"eventId": "n1", "channel": "E3", "timestampMs": 2000}]}
            [action] = play(ReactiveAgent(seed=seed, skipRate=0, wrongRate=1), one, 10)
            self.assertNotEqual(action["channel"], "E3")

    def test_prng_is_32_bit_and_in_unit_interval(self):
        rng = mulberry32(1)
        values = [rng() for _ in range(1000)]
        self.assertTrue(all(0 <= v < 1 for v in values))
        self.assertEqual([mulberry32(1)() for _ in range(2)][0], values[0])
        self.assertNotEqual(mulberry32(1)(), mulberry32(2)())
        self.assertEqual(mulberry32(2**32 + 5)(), mulberry32(5)())


if __name__ == "__main__":
    unittest.main()
