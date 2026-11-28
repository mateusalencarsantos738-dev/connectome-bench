import shutil
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import scipy.sparse as sp
    from src.agents import train_brain
    from src.agents.brain_agent import (CENTERS, BrainAgent, BrainConfig, BrainModel, Replay, choose_neurons, collect, decisions_from_features, encode,
                                        fit_readout, labels)
    from src.agents.headless import run_episode
    from src.agents.sequences import generate_sequence
    from src.brain.reservoir import Reservoir
    HAVE = True
except ImportError:  # the system python has no numpy; run these with the project's venv
    HAVE = False


def small_core(n=500, seed=0):
    rng = np.random.default_rng(seed)
    rows = list(range(n)) + list(rng.integers(0, n, n * 4))
    cols = [(i + 1) % n for i in range(n)] + list(rng.integers(0, n, n * 4))
    return sp.coo_matrix((rng.integers(1, 20, len(rows)).astype(np.float32), (rows, cols)), shape=(n, n)).tocsr()


def tiny_config(**extra):
    return BrainConfig(group_size=2, readout_size=150, gain=1.0, **extra)


def obs(notes, time_ms=0):
    return {"schema": "mosca-observation/1", "timeMs": time_ms, "tickMs": 10, "durationMs": 4000, "lookaheadMs": 600, "pastMs": 200,
            "upcoming": [{"id": f"n{i}", "channel": c, "inMs": t, "holdMs": 0} for i, (c, t) in enumerate(notes)]}


def trained_tiny_agent(seed=1):
    config, core = tiny_config(seed=seed), small_core()
    groups, readout = choose_neurons(core.shape[0], config)
    songs = [generate_sequence(p, 10 + i, durationMs=8000) for i, p in enumerate(("easy", "medium", "motif", "hard"))]
    data = [collect(Reservoir(core, gain=config.gain), config, groups, readout, s) for s in songs]
    mean, std, weights, bias = fit_readout([f for f, _ in data], [y for _, y in data], config.ridge)
    model = BrainModel(config, groups, readout, mean, std, weights, bias, "test-sha")
    # same procedure as the real training: the press threshold is tuned on separate validation songs, never on the test song
    val = [generate_sequence(p, 50 + i, durationMs=6000) for i, p in enumerate(("easy", "motif"))]
    val_features = [collect(Reservoir(core, gain=config.gain), config, groups, readout, s)[0] for s in val]
    model.config.tau, _ = train_brain.tune_tau(model, val_features, val)
    return model, core


@unittest.skipUnless(HAVE, "numpy/scipy/pandas ausentes (use venv/bin/python)")
class EncodingTests(unittest.TestCase):
    def test_a_note_becomes_a_bump_at_its_time_to_hit_on_its_own_channel_only(self):
        u = encode(obs([("E3", 0)]))
        self.assertEqual(u.shape, (5, len(CENTERS)))
        self.assertEqual(int(np.argmax(u[2])), int(np.argmin(np.abs(CENTERS - 0))))
        self.assertAlmostEqual(float(u[2].max()), 1.0, places=5)
        self.assertEqual(float(np.abs(np.delete(u, 2, axis=0)).max()), 0.0)
        self.assertEqual(int(np.argmax(encode(obs([("E1", 300)]))[0])), int(np.argmin(np.abs(CENTERS - 300))))

    def test_overlapping_notes_are_clipped_and_an_empty_observation_is_silent(self):
        self.assertLessEqual(float(encode(obs([("E2", 0), ("E2", 5), ("E2", -5)])).max()), 1.0)
        self.assertEqual(float(encode(obs([])).max()), 0.0)

    def test_teacher_labels_mark_only_notes_within_the_window(self):
        y = labels(obs([("E1", 20), ("E2", 40), ("E4", -30), ("E5", 600)]), 30.0)
        self.assertEqual(y.tolist(), [1, 0, 0, 1, 0])

    def test_input_and_readout_neurons_are_seeded_disjoint_and_distinct(self):
        config = tiny_config(seed=4)
        a, b = choose_neurons(500, config), choose_neurons(500, config)
        np.testing.assert_array_equal(a[0], b[0]); np.testing.assert_array_equal(a[1], b[1])
        self.assertEqual(len(np.unique(a[0])), a[0].size)
        self.assertFalse(set(a[0].reshape(-1)) & set(a[1]))
        self.assertNotEqual(a[0].tolist(), choose_neurons(500, tiny_config(seed=5))[0].tolist())
        with self.assertRaises(ValueError):
            choose_neurons(100, config)


@unittest.skipUnless(HAVE, "numpy/scipy/pandas ausentes (use venv/bin/python)")
class ReadoutTests(unittest.TestCase):
    def test_ridge_matches_the_closed_form_and_recovers_a_linear_map(self):
        rng = np.random.default_rng(0)
        x, true_w = rng.normal(size=(400, 6)), rng.normal(size=(6, 2))
        y = x @ true_w + 0.5
        mean, std, w, b = fit_readout([x[:200], x[200:]], [y[:200], y[200:]], 1e-8)
        pred = ((x - mean) / std) @ w + b
        np.testing.assert_allclose(pred, y, atol=1e-3)
        z = (x - x.mean(axis=0)) / (x.std(axis=0) + 1e-6)
        expected = np.linalg.solve(z.T @ z / len(z) + 0.3 * np.eye(6), z.T @ (y - y.mean(axis=0)) / len(z))
        np.testing.assert_allclose(fit_readout([x], [y], 0.3)[2], expected, atol=1e-4)

    def test_model_save_and_load_round_trip_exactly_and_refuse_unknown_versions(self):
        model, _ = trained_tiny_agent()
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "m.npz"
            digest = model.save(path)
            loaded = BrainModel.load(path)
            self.assertEqual(len(digest), 64)
            for name in ("input_groups", "readout_index", "mean", "std", "weights", "bias"):
                np.testing.assert_array_equal(getattr(loaded, name), getattr(model, name))
            self.assertEqual(loaded.config, model.config)
            self.assertEqual(loaded.core_sha256, "test-sha")
            raw = dict(np.load(path)); raw["version"] = np.array(99)
            np.savez(Path(folder) / "bad.npz", **raw)
            with self.assertRaises(ValueError):
                BrainModel.load(Path(folder) / "bad.npz")


@unittest.skipUnless(HAVE, "numpy/scipy/pandas ausentes (use venv/bin/python)")
class PressRuleTests(unittest.TestCase):
    def fake_model(self, tau=0.5, refractory=80):
        config = BrainConfig(tau=tau, refractory_ms=refractory)
        weights = np.zeros((1, 5), dtype=np.float32)
        weights[0, 2] = 1.0  # channel E3 follows the single feature
        return BrainModel(config, np.zeros((1, 1), dtype=np.int64), np.array([0]), np.zeros(1, np.float32), np.ones(1, np.float32), weights, np.zeros(5, np.float32), "x")

    def test_threshold_and_refractory_period_decide_when_a_key_is_pressed(self):
        model = self.fake_model()
        feature = np.array([[0.1], [0.6], [0.9], [0.9], [0.9], [0.9], [0.9], [0.9], [0.9], [0.9], [0.9], [0.9]], dtype=np.float32)
        out = decisions_from_features(model, feature, 0.5)
        self.assertEqual(sorted(out), [10, 90])
        self.assertEqual(out[10], [{"channel": "E3", "atMs": 10}])
        self.assertEqual(decisions_from_features(model, feature, 0.95), {})
        self.assertEqual(sorted(decisions_from_features(self.fake_model(refractory=0), feature, 0.5)), list(range(10, 120, 10)))

    def test_replay_returns_the_recorded_actions_at_their_tick(self):
        replay = Replay({20: [{"channel": "E1", "atMs": 20}]})
        self.assertEqual(replay.decide({"timeMs": 20}), [{"channel": "E1", "atMs": 20}])
        self.assertEqual(replay.decide({"timeMs": 30}), [])


@unittest.skipUnless(HAVE and shutil.which("node"), "numpy/scipy ou Node ausentes")
class AgentTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.core = trained_tiny_agent()

    def agent(self):
        return BrainAgent(self.model, Reservoir(self.core, gain=self.model.config.gain))

    def test_agent_contract_label_and_honest_naming(self):
        agent = self.agent()
        self.assertEqual(agent.kind, "connectome-reservoir")
        self.assertIn("leitor treinado", agent.label)
        self.assertRegex(agent.label, r"\(FlyWire v783, 500 neurônios\)", "thousands separator only inside the number")
        self.assertNotIn("neural-model", agent.kind)
        self.assertTrue(agent.params["trainedReadoutOnly"])
        self.assertEqual(agent.observation_spec, {"lookaheadMs": 600, "pastMs": 200})

    def test_decide_returns_valid_actions_and_telemetry_and_reset_replays_the_same_run(self):
        agent = self.agent()
        def play():
            agent.reset()
            seen = []
            for t in range(0, 3000, 10):
                actions = agent.decide(obs([("E2", 700 - t % 700), ("E4", 1200 - t % 700)] if t % 500 < 100 else [], time_ms=t))
                for a in actions:
                    self.assertIn(a["channel"], ("E1", "E2", "E3", "E4", "E5")); self.assertEqual(a["atMs"], t)
                seen.append(actions)
            return seen
        first = play()
        self.assertEqual(first, play())
        self.assertEqual(len(agent.last["scores"]), 5); self.assertEqual(len(agent.last["activity"]), 5)
        agent.reset()
        self.assertEqual(agent.last["meanAbs"], 0.0)

    def test_the_trained_network_plays_a_song_it_never_saw_through_the_headless_engine(self):
        sequence = generate_sequence("medium", 99, durationMs=8000)
        summary = run_episode(self.agent(), sequence)
        performance = summary["performance"]
        self.assertGreaterEqual(performance["accuracyPercent"], 90.0, performance)
        self.assertEqual(summary["controller"]["kind"], "connectome-reservoir")
        self.assertGreater(summary["compute"]["decisions"], 700)

    def test_two_runs_of_the_same_agent_are_identical(self):
        sequence = generate_sequence("hard", 98, durationMs=6000)
        agent = self.agent()
        a, b = run_episode(agent, sequence)["performance"], run_episode(agent, sequence)["performance"]
        self.assertEqual(a, b)

    def test_an_agent_refuses_a_model_trained_on_another_dataset(self):
        from unittest import mock
        fake_core = mock.Mock(source_sha256="different", matrix=self.core)
        with mock.patch.object(train_brain, "load_core", return_value=fake_core), self.assertRaisesRegex(ValueError, "outro dataset"):
            train_brain.build_agent(self.model)


@unittest.skipUnless(HAVE and shutil.which("node"), "numpy/scipy ou Node ausentes")
class LiveBridgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.model, cls.core = trained_tiny_agent()

    def agent(self):
        return BrainAgent(self.model, Reservoir(self.core, gain=self.model.config.gain))

    def test_shifted_observation_puts_notes_further_away_and_drops_those_not_yet_visible(self):
        from src.agents.brain_agent import shifted
        o = obs([("E1", 580), ("E2", 100), ("E3", -150)], time_ms=1000)
        back = shifted(o, 30)
        self.assertEqual(back["timeMs"], 970)
        self.assertEqual([(n["channel"], n["inMs"]) for n in back["upcoming"]], [("E2", 130), ("E3", -120)])
        self.assertEqual(o["timeMs"], 1000, "the original is untouched")

    def test_skipped_ticks_are_replayed_so_the_network_keeps_its_own_time_step(self):
        agent = self.agent()
        steps = []
        original = agent.reservoir.step
        agent.reservoir.step = lambda *args, **kw: (steps.append(1), original(*args, **kw))[1]
        agent.decide(obs([], time_ms=0));   self.assertEqual(len(steps), 1)
        agent.decide(obs([], time_ms=10));  self.assertEqual(len(steps), 2, "consecutive ticks: one step each")
        agent.decide(obs([], time_ms=60));  self.assertEqual(len(steps), 2 + 5, "10 -> 60 ms: four missed steps are replayed, then the current one")
        self.assertEqual(agent.decide(obs([("E1", 0)], time_ms=60)), [], "the same time again is ignored")
        self.assertEqual(len(steps), 7, "and does not step the network")
        with self.assertRaisesRegex(ValueError, "voltou"):
            agent.decide(obs([], time_ms=50))
        self.assertEqual(len(steps), 7, "a backwards observation changes nothing")
        agent.decide(obs([], time_ms=5000)); self.assertEqual(len(steps), 7 + 51, "a long gap is capped at 50 replayed steps")
        agent.reset()
        agent.decide(obs([], time_ms=300)); self.assertEqual(len(steps), 59, "after a reset there is nothing to catch up")

    def test_seed_is_fixed_by_the_trained_model(self):
        agent = self.agent()
        agent.reset(seed=self.model.config.seed)
        with self.assertRaisesRegex(ValueError, "fixa"):
            agent.reset(seed=self.model.config.seed + 1)

    def test_the_live_server_serves_the_brain_with_its_tick_telemetry_and_identical_decisions(self):
        import http.client, json, threading
        from src.agents.live_server import make_server
        served, local = self.agent(), self.agent()
        served.implementation = "python-numpy"
        server = make_server("127.0.0.1", 0, served)
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=5)))
        port = server.server_address[1]
        def call(method, path, body=None):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
            c.request(method, path, body=json.dumps(body) if body is not None else None, headers={"Content-Type": "application/json"})
            r = c.getresponse(); data = json.loads(r.read() or "null"); c.close(); return r.status, data
        status, hello = call("GET", "/hello")
        self.assertEqual((status, hello["kind"], hello["tickMs"], hello["implementation"]), (200, "connectome-reservoir", 10, "python-numpy"))
        self.assertIn("leitor treinado", hello["label"]); self.assertTrue(hello["params"]["trainedReadoutOnly"])
        self.assertEqual(call("POST", "/reset", {"seed": self.model.config.seed + 5})[0], 400)
        self.assertEqual(call("POST", "/reset", {})[0], 200)
        self.assertEqual(call("POST", "/decide", obs([], time_ms=100))[0], 200)
        status, reply = call("POST", "/decide", obs([], time_ms=40))
        self.assertEqual(status, 400); self.assertIn("voltou", reply["error"])
        self.assertEqual(call("POST", "/reset", {})[0], 200)
        local.reset()
        for t in range(0, 600, 10):
            observation = obs([("E2", 300 - t), ("E5", 500 - t)] if t < 300 else [], time_ms=t)
            status, reply = call("POST", "/decide", observation)
            expected = local.decide(observation)
            self.assertEqual((status, reply["actions"]), (200, expected), f"tick {t}")
            telemetry = reply["telemetry"]
            self.assertEqual(len(telemetry["scores"]), 5); self.assertEqual(len(telemetry["activity"]), 5)
            self.assertEqual(telemetry["scores"], local.last["scores"])
            self.assertTrue(telemetry["meanAbs"] >= 0)

    def test_the_reactive_baseline_has_no_telemetry_and_no_preferred_tick(self):
        import http.client, json, threading
        from src.agents.live_server import make_server
        from src.agents.reactive import ReactiveAgent
        server = make_server("127.0.0.1", 0, ReactiveAgent(seed=1))
        thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
        self.addCleanup(lambda: (server.shutdown(), server.server_close(), thread.join(timeout=5)))
        c = http.client.HTTPConnection("127.0.0.1", server.server_address[1], timeout=10)
        c.request("GET", "/hello"); hello = json.loads(c.getresponse().read())
        self.assertNotIn("tickMs", hello); self.assertEqual(hello["implementation"], "python-stdlib")
        c.request("POST", "/decide", body=json.dumps(obs([("E1", 10)])), headers={"Content-Type": "application/json"})
        self.assertNotIn("telemetry", json.loads(c.getresponse().read()))
        c.close()


if __name__ == "__main__":
    unittest.main()
