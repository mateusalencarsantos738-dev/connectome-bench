import json
import shutil
import subprocess
import sys
import unittest

from src.agents.benchmark import REFERENCE_AGENTS, run_suite
from src.agents.headless import aggregate, run_episode
from src.agents.sequences import CHANNELS, DEFAULTS, MIN_GAP_FLOOR_MS, NOTE_MS, PRESETS, generate_sequence

NODE = shutil.which("node")
# Regression pins: a change here means the generator changed, which silently invalidates every earlier comparison.
PINNED = {"easy": "5f53aef8244b0dee3551b99f29dd686f4ed5ef736d34e554dbdeb4b5e15d0e8c",
          "medium": "d750f1658446da9241d3d2f2d3686aac9973a810c8248ce81ece1f492c6c51cd",
          "hard": "21339896eb3a04b3285f65475503e768e5c4cbe2b9a2a594dac6a2be6414d0e5",
          "motif": "91411e6e68efb9e2e8bab7d6b11d5e425d371e5c89f0e6b9fcd70abfa024e0c4"}


def gaps(sequence):
    times = [e["timestampMs"] for e in sequence["events"]]
    return [b - a for a, b in zip(times, times[1:])]


class GeneratorTests(unittest.TestCase):
    def test_same_preset_and_seed_give_byte_identical_sequences_and_other_seeds_differ(self):
        for name in PRESETS:
            a, b = generate_sequence(name, 7), generate_sequence(name, 7)
            self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(b, sort_keys=True))
            self.assertNotEqual(a["meta"]["sha256"], generate_sequence(name, 8)["meta"]["sha256"])
        self.assertEqual(len({generate_sequence(name, 1)["meta"]["sha256"] for name in PRESETS}), len(PRESETS))

    def test_pinned_fingerprints_catch_an_accidental_change_of_the_generator(self):
        for name, digest in PINNED.items():
            self.assertEqual(generate_sequence(name, 1)["meta"]["sha256"], digest, name)

    def test_every_preset_and_seed_yields_a_valid_sequence(self):
        for name, preset in PRESETS.items():
            params = {**DEFAULTS, **preset}
            for seed in range(1, 41):
                sequence = generate_sequence(name, seed)
                events = sequence["events"]
                ids = [e["eventId"] for e in events]
                self.assertEqual(len(set(ids)), len(ids))
                times = [e["timestampMs"] for e in events]
                self.assertEqual(times, sorted(times))
                self.assertTrue(all(isinstance(t, int) for t in times))
                self.assertEqual(times[0], params["leadInMs"])
                self.assertLessEqual(times[-1] + NOTE_MS, sequence["durationMs"] - params["tailMs"])
                self.assertTrue(all(e["channel"] in params["channels"] for e in events))
                self.assertTrue(all(g >= MIN_GAP_FLOOR_MS for g in gaps(sequence)))
                self.assertEqual(sequence["meta"]["notes"], len(events))
                if params["pattern"] == "random":
                    self.assertTrue(all(params["gapMs"][0] <= g <= params["gapMs"][1] for g in gaps(sequence)), f"{name} {seed}")

    def test_easy_uses_three_channels_and_never_repeats_one_immediately(self):
        for seed in range(1, 21):
            channels = [e["channel"] for e in generate_sequence("easy", seed)["events"]]
            self.assertLessEqual(set(channels), {"E1", "E3", "E5"})
            self.assertTrue(all(a != b for a, b in zip(channels, channels[1:])))

    def test_difficulty_increases_density(self):
        dens = {name: sum(generate_sequence(name, s)["meta"]["densityPerSec"] for s in range(1, 11)) / 10 for name in ("easy", "medium", "hard")}
        self.assertLess(dens["easy"], dens["medium"])
        self.assertLess(dens["medium"], dens["hard"])

    def test_motif_repeats_the_same_channels_with_only_small_timing_jitter(self):
        for seed in range(1, 11):
            sequence = generate_sequence("motif", seed)
            k, jitter = DEFAULTS["motifLength"], PRESETS["motif"]["jitterMs"]
            channels = [e["channel"] for e in sequence["events"]]
            self.assertTrue(all(channels[i] == channels[i % k] for i in range(len(channels))), "period = motifLength")
            g = gaps(sequence)
            self.assertTrue(all(abs(g[i] - g[i % k]) <= 2 * jitter for i in range(len(g))), f"seed {seed}")

    def test_sustain_is_optional_bounded_and_does_not_move_the_notes(self):
        plain = generate_sequence("medium", 3)
        held = generate_sequence("medium", 3, sustainRate=1.0)
        self.assertTrue(all("sustainMs" not in e for e in plain["events"]))
        self.assertTrue(all(e["timestampMs"] == f["timestampMs"] and e["channel"] == f["channel"] for e, f in zip(plain["events"], held["events"])))
        limit = held["durationMs"] - DEFAULTS["tailMs"]
        sustained = [e for e in held["events"] if "sustainMs" in e]
        self.assertGreater(len(sustained), len(held["events"]) // 2)
        self.assertTrue(all(200 <= e["sustainMs"] <= 1200 and e["timestampMs"] + e["sustainMs"] <= limit for e in sustained))

    def test_a_sustain_that_would_be_shorter_than_200_ms_near_the_end_is_not_created(self):
        # Last note at 4800 ms with tail 600: only 190 ms remain before the tail, so it must stay a plain note.
        sequence = generate_sequence({"gapMs": [200, 200], "durationMs": 5790}, 1, sustainRate=1.0)
        last = sequence["events"][-1]
        self.assertEqual(last["timestampMs"], 5000)
        self.assertEqual(sequence["durationMs"] - DEFAULTS["tailMs"] - last["timestampMs"], 190)
        self.assertNotIn("sustainMs", last)
        self.assertTrue(all("sustainMs" in e for e in sequence["events"][:-4]), "earlier notes still get their sustain")

    def test_parameters_and_presets_are_validated(self):
        bad = [("nope", {}), (5, {}), ({"gapMs": [10, 100]}, {}), ({"gapMs": [500, 300]}, {}), ({"channels": []}, {}), ({"channels": ["E9"]}, {}),
               ({"channels": ["E1", "E1"]}, {}), ({"channels": ["E1"], "noRepeat": True}, {}), ({"pattern": "wave"}, {}), ({"durationMs": 100}, {}),
               ({"durationMs": 3000, "leadInMs": 2500, "tailMs": 800}, {}), ({"pattern": "motif", "gapMs": [60, 100], "jitterMs": 30}, {}), ({"sustainRate": 2}, {}),
               ({"sustainMs": [100, 500]}, {}), ({"unknown": 1}, {}), ({"motifLength": 1}, {}), ("easy", {"durationMs": True})]
        for preset, extra in bad:
            with self.subTest(preset=preset, extra=extra), self.assertRaises(ValueError):
                generate_sequence(preset, 1, **extra)
        for seed in (-1, 1.5, True, "1", 2 ** 32):
            with self.subTest(seed=seed), self.assertRaises(ValueError):
                generate_sequence("easy", seed)
        custom = generate_sequence({"gapMs": [200, 200], "durationMs": 8000}, 1)
        self.assertIsNone(custom["meta"]["preset"])
        self.assertTrue(all(g == 200 for g in gaps(custom)))
        self.assertEqual(generate_sequence("easy", 1, durationMs=10000)["durationMs"], 10000)


@unittest.skipUnless(NODE, "Node.js não encontrado")
class EngineAndSuiteTests(unittest.TestCase):
    def test_the_engine_accepts_every_preset_and_an_idle_agent_misses_every_note(self):
        class Idle:
            kind, label, params, observation_spec = "scripted-test", "parado", None, None
            def reset(self): pass
            def decide(self, observation): return []
        for name in PRESETS:
            sequence = generate_sequence(name, 2)
            summary = run_episode(Idle(), sequence)
            self.assertEqual(summary["performance"]["misses"], sequence["meta"]["notes"], name)
            self.assertEqual(summary["task"]["durationMs"], sequence["durationMs"])

    def test_ceiling_and_floor_anchor_the_scale_and_the_baseline_sits_between(self):
        for name in PRESETS:
            sequence = generate_sequence(name, 1)
            ceiling = run_episode(REFERENCE_AGENTS["ceiling"](1), sequence)["performance"]
            floor = run_episode(REFERENCE_AGENTS["floor"](1), sequence)["performance"]
            baseline = run_episode(REFERENCE_AGENTS["reactive"](1), sequence)["performance"]
            self.assertEqual(ceiling["accuracyPercent"], 100, f"{name}: ceiling")
            self.assertLessEqual(floor["accuracyPercent"], 2, f"{name}: floor")
            self.assertTrue(floor["accuracyPercent"] < baseline["accuracyPercent"] < 100, f"{name}: baseline {baseline['accuracyPercent']}")

    def test_suite_pools_episodes_deterministically_and_reports_each_sequence(self):
        run = lambda: run_suite(REFERENCE_AGENTS["reactive"], ["easy"], [1, 2], [1, 2])
        a, b = run(), run()
        self.assertEqual(len(a["rows"]), 4)
        self.assertEqual([r["performance"] for r in a["rows"]], [r["performance"] for r in b["rows"]])
        self.assertEqual(set(a["sequences"]), {"easy-s1", "easy-s2"})
        self.assertEqual(a["sequences"]["easy-s1"]["sha256"], PINNED["easy"])
        self.assertEqual(a["aggregate"]["easy"]["n"], 4)
        self.assertEqual(a["aggregate"]["easy"]["notesPlanned"]["min"], min(s["notes"] for s in a["sequences"].values()))

    def test_command_line_prints_json_and_rejects_unknown_presets(self):
        ok = subprocess.run([sys.executable, "-m", "src.agents.benchmark", "ceiling", "--presets", "easy", "--sequence-seeds", "1", "--agent-seeds", "1"],
                            capture_output=True, text=True, timeout=120)
        self.assertEqual(ok.returncode, 0, ok.stderr)
        report = json.loads(ok.stdout)
        self.assertEqual(report["aggregate"]["easy"]["accuracyPercent"]["mean"], 100)
        self.assertEqual(report["config"]["agent"], "ceiling")
        bad = subprocess.run([sys.executable, "-m", "src.agents.benchmark", "reactive", "--presets", "nope"], capture_output=True, text=True, timeout=60)
        self.assertEqual(bad.returncode, 2)
        self.assertIn("preset desconhecido", bad.stderr)


class AggregateNotesTests(unittest.TestCase):
    def test_pooling_sequences_of_different_length_reports_the_range_not_the_first_value(self):
        def fake(notes):
            base = {"score": 0, "hits": 0, "wrong": 0, "outside": 0, "misses": 0, "accuracyPercent": 0, "bestCombo": 0}
            return {"controller": {"kind": "reactive-baseline"}, "task": {"notesPlanned": notes}, "performance": base}
        result = aggregate([fake(20), fake(30), fake(40)])
        self.assertEqual(result["notesPlanned"], {"mean": 30, "min": 20, "max": 40})


if __name__ == "__main__":
    unittest.main()
