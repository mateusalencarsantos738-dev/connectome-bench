import json
import shutil
import subprocess
import time
import unittest

from src.agents.headless import ENGINE, HeadlessError, _parse_seeds, aggregate, compute_stats, run_batch, run_episode
from src.agents.reactive import ReactiveAgent

NODE = shutil.which("node")


def task_part(summary):
    """Everything except the wall-clock measurement, which legitimately differs between runs."""
    return {key: value for key, value in summary.items() if key not in ("compute", "computeNote")}


def counts(summary):
    p = summary["performance"]
    return [p["hits"], p["wrong"], p["outside"], p["misses"], p["score"], p["bestCombo"]]


class Wrapped:
    """Delegates to a ReactiveAgent and lets a test hook into decide()."""
    def __init__(self, inner, hook=None, kind=None):
        self.inner, self.hook = inner, hook
        self.kind = kind or inner.kind
        self.label, self.params, self.observation_spec = inner.label, inner.params, inner.observation_spec

    def reset(self):
        self.inner.reset()

    def decide(self, observation):
        if self.hook:
            self.hook(observation)
        return self.inner.decide(observation)


class Custom:
    kind = "scripted-test"
    label = "agente de teste"
    params = None
    observation_spec = None

    def __init__(self, decide):
        self._decide = decide

    def reset(self):
        pass

    def decide(self, observation):
        return self._decide(observation)


@unittest.skipUnless(NODE, "Node.js não encontrado")
class HeadlessTests(unittest.TestCase):
    def test_python_agent_through_the_node_engine_reproduces_the_in_page_results(self):
        # Same numbers as the JavaScript tests and the browser runs (pinned there too): the engine reuses the page's rules.
        expected = {("demo20", 1): [18, 2, 0, 0, 1800, 13], ("demo20", 2): [16, 2, 0, 2, 1600, 6], ("demo20", 7): [14, 4, 1, 2, 1400, 6],
                    ("demo23", 1): [20, 2, 1, 1, 2000, 14]}
        for (sequence, seed), want in expected.items():
            with self.subTest(sequence=sequence, seed=seed):
                self.assertEqual(counts(run_episode(ReactiveAgent(seed=seed), sequence)), want)

    def test_summary_is_labelled_headless_python_and_measured_apart_from_the_task(self):
        summary = run_episode(ReactiveAgent(seed=1), "demo20")
        self.assertEqual(summary["schema"], "mosca-run-summary/1")
        self.assertEqual(summary["controller"]["transport"], "headless-lockstep")
        self.assertEqual(summary["controller"]["implementation"], "python")
        self.assertEqual(summary["controller"]["kind"], "reactive-baseline")
        self.assertEqual(summary["task"]["notesPlanned"], 20)
        compute = summary["compute"]
        self.assertEqual((compute["schema"], compute["decisions"], compute["clock"]), ("mosca-compute/1", 401, "time.perf_counter"))
        self.assertIsNone(compute["memory"])
        self.assertIn("agent.decide()", compute["scope"])
        self.assertRegex(summary["computeNote"], "medida nesta execução")
        self.assertIn("Não são atividade neural", summary["disclaimer"])

    def test_two_runs_are_identical_apart_from_the_measurement(self):
        first, second = run_episode(ReactiveAgent(seed=3), "demo23"), run_episode(ReactiveAgent(seed=3), "demo23")
        self.assertEqual(json.dumps(task_part(first), sort_keys=True), json.dumps(task_part(second), sort_keys=True))

    def test_a_slow_agent_plays_exactly_like_a_fast_one_and_only_its_cost_differs(self):
        fast = run_episode(ReactiveAgent(seed=1), "demo20", tick_ms=50)
        slow = run_episode(Wrapped(ReactiveAgent(seed=1), hook=lambda _obs: time.sleep(0.004)), "demo20", tick_ms=50)
        self.assertEqual(json.dumps(task_part(slow), sort_keys=True), json.dumps(task_part(fast), sort_keys=True),
                         "wall-clock speed must not change the game")
        self.assertGreater(slow["compute"]["meanDecisionMs"], 3.0)
        self.assertLess(fast["compute"]["meanDecisionMs"], 1.0)

    def test_the_same_agent_object_can_play_twice_because_every_episode_resets_it(self):
        agent = ReactiveAgent(seed=5)
        first, second = run_episode(agent, "demo20"), run_episode(agent, "demo20")
        self.assertEqual(json.dumps(task_part(first), sort_keys=True), json.dumps(task_part(second), sort_keys=True))

    def test_the_agent_gets_only_the_observation_every_tick(self):
        seen = []
        run_episode(Wrapped(ReactiveAgent(seed=1), hook=seen.append), "demo20")
        self.assertEqual(len(seen), 401)
        self.assertEqual([o["timeMs"] for o in seen[:3]], [0, 10, 20])
        self.assertEqual(set(seen[0]), {"schema", "timeMs", "tickMs", "durationMs", "lookaheadMs", "pastMs", "upcoming"})
        self.assertEqual((seen[0]["schema"], seen[0]["tickMs"], seen[0]["durationMs"]), ("mosca-observation/1", 10, 4000))
        for observation in seen:
            for note in observation["upcoming"]:
                self.assertTrue(-200 <= note["inMs"] <= 600)
                self.assertEqual(set(note), {"id", "channel", "inMs", "holdMs"})
        self.assertLess(max(len(o["upcoming"]) for o in seen), 20, "never the whole score at once")

    def test_tick_size_changes_the_number_of_decisions(self):
        self.assertEqual(run_episode(ReactiveAgent(seed=1), "demo20", tick_ms=20)["compute"]["decisions"], 201)

    def test_a_custom_sequence_is_accepted_and_a_perfect_agent_hits_everything(self):
        sequence = {"durationMs": 2000, "events": [{"eventId": "a", "channel": "E2", "timestampMs": 300},
                                                   {"eventId": "b", "channel": "E5", "timestampMs": 900, "sustainMs": 600},
                                                   {"eventId": "c", "channel": "E1", "timestampMs": 1500}]}
        targets = {300: "E2", 900: "E5", 1500: "E1"}
        agent = Custom(lambda obs: [{"channel": targets[int(obs["timeMs"])], "atMs": obs["timeMs"]}] if int(obs["timeMs"]) in targets else [])
        summary = run_episode(agent, sequence)
        self.assertEqual(counts(summary)[:5], [3, 0, 0, 0, 300])
        self.assertEqual(summary["task"]["notesPlanned"], 3)

    def test_invalid_sequences_are_refused(self):
        for bad in ("nope", {"events": [], "durationMs": -1}, {"durationMs": 1000, "events": [{"eventId": "a", "channel": "E9", "timestampMs": 5}]},
                    {"durationMs": 1000, "events": [{"eventId": "a", "channel": "E1", "timestampMs": 5000}]}, 5):
            with self.subTest(bad=str(bad)[:50]), self.assertRaises(HeadlessError):
                run_episode(Custom(lambda obs: []), bad)

    def test_disallowed_kinds_and_invalid_actions_stop_the_run_with_a_clear_error(self):
        with self.assertRaisesRegex(HeadlessError, "não permitido"):
            run_episode(Wrapped(ReactiveAgent(), kind="neural-model"), "demo20")
        for bad, pattern in (([{"channel": "E9", "atMs": 5}], "Canal"), ([{"channel": "E1", "atMs": -5}], "intervalo"),
                             ([{"channel": "E1", "atMs": 99999}], "intervalo"), ("not a list", "lista"), ([None], "Canal")):
            with self.subTest(bad=bad), self.assertRaisesRegex(HeadlessError, pattern):
                run_episode(Custom(lambda obs, bad=bad: bad), "demo20")

    def test_an_exception_in_the_agent_propagates_and_nothing_is_left_running(self):
        def boom(_obs):
            raise RuntimeError("falha do agente")
        before = subprocess.run(["pgrep", "-fc", str(ENGINE)], capture_output=True, text=True).stdout.strip() or "0"
        with self.assertRaisesRegex(RuntimeError, "falha do agente"):
            run_episode(Custom(boom), "demo20")
        time.sleep(0.3)
        after = subprocess.run(["pgrep", "-fc", str(ENGINE)], capture_output=True, text=True).stdout.strip() or "0"
        self.assertEqual(before, after, "no orphaned engine process")

    def test_a_too_slow_agent_hits_the_episode_deadline_and_the_engine_is_killed(self):
        # The deadline is enforced between decisions; a single decide() that never returns cannot be interrupted
        # from outside (it runs in the caller's thread) - see the module docstring.
        started = time.perf_counter()
        with self.assertRaisesRegex(HeadlessError, "Tempo esgotado"):
            run_episode(Wrapped(ReactiveAgent(), hook=lambda _obs: time.sleep(0.3)), "demo20", timeout_s=0.5)
        self.assertLess(time.perf_counter() - started, 3.0)

    def test_missing_node_gives_a_clear_error(self):
        with self.assertRaisesRegex(HeadlessError, "Node.js não encontrado"):
            run_episode(ReactiveAgent(), "demo20", node="definitely-not-a-node-binary")

    def test_batch_runs_one_fresh_agent_per_seed_and_matches_single_runs(self):
        batch = run_batch(lambda seed: ReactiveAgent(seed=seed), [1, 2, 7], "demo20")
        self.assertEqual([counts(s) for s in batch], [[18, 2, 0, 0, 1800, 13], [16, 2, 0, 2, 1600, 6], [14, 4, 1, 2, 1400, 6]])

    def test_engine_speaks_only_protocol_lines_and_refuses_garbage(self):
        def talk(data):
            return subprocess.run([NODE, str(ENGINE)], input=data, capture_output=True, text=True, timeout=20)
        for data, message in (("not json\n", "não é JSON"), ('{"type":"actions"}\n', "Esperava"),
                              ('{"type":"start","sequence":"demo20","agent":{"kind":"neural-model","label":"x"}}\n', "não permitido"),
                              ('{"type":"start","sequence":"demo20","agent":{"kind":"reactive-baseline","label":""}}\n', "Rótulo"),
                              ('{"type":"start","sequence":"demo20","agent":{"kind":"reactive-baseline","label":"x"},"tickMs":1}\n', "tickMs")):
            with self.subTest(data=data[:40]):
                result = talk(data)
                self.assertEqual(result.returncode, 1)
                lines = result.stdout.strip().splitlines()
                self.assertEqual(len(lines), 1)
                reply = json.loads(lines[0])
                self.assertEqual(reply["type"], "error")
                self.assertIn(message, reply["message"])
        closed = talk("")
        self.assertEqual((closed.returncode, closed.stdout), (2, ""), "host gone: quiet exit")


class AggregateTests(unittest.TestCase):
    def fake(self, **performance):
        base = {"score": 0, "hits": 0, "wrong": 0, "outside": 0, "misses": 0, "accuracyPercent": 0, "bestCombo": 0}
        return {"controller": {"kind": "reactive-baseline"}, "task": {"notesPlanned": 20}, "performance": {**base, **performance}}

    def test_mean_sample_stdev_min_max(self):
        result = aggregate([self.fake(hits=10), self.fake(hits=14), self.fake(hits=18)])
        self.assertEqual(result["n"], 3)
        self.assertEqual((result["hits"]["mean"], result["hits"]["min"], result["hits"]["max"]), (14, 10, 18))
        self.assertAlmostEqual(result["hits"]["stdev"], 4.0)
        self.assertEqual(result["wrong"]["stdev"], 0.0)
        self.assertEqual(aggregate([self.fake(hits=5)])["hits"]["stdev"], 0.0)
        with self.assertRaises(ValueError):
            aggregate([])

    def test_compute_stats_match_the_browser_definition(self):
        stats = compute_stats([1, 2, 3, 4, 1, 2, 3, 4, 1, 2, 3])
        self.assertEqual((stats["decisions"], stats["totalDecisionMs"], stats["maxDecisionMs"], stats["p95DecisionMs"]), (11, 26, 4, 4))
        self.assertAlmostEqual(stats["meanDecisionMs"], 26 / 11)
        empty = compute_stats([])
        self.assertEqual((empty["decisions"], empty["meanDecisionMs"], empty["p95DecisionMs"], empty["maxDecisionMs"]), (0, None, None, None))

    def test_seed_ranges(self):
        self.assertEqual(_parse_seeds("1-3"), [1, 2, 3])
        self.assertEqual(_parse_seeds("1,5,9"), [1, 5, 9])
        self.assertEqual(_parse_seeds("2-3,7"), [2, 3, 7])


if __name__ == "__main__":
    unittest.main()
