import gzip
import json
import tempfile
import unittest
from pathlib import Path

try:
    import numpy as np
    import scipy.sparse as sp
    from src.brain.connectome import (ConnectomeError, build_adjacency, expected_sha256, load_core, sha256_file, strong_core, RAW, MANIFEST)
    from src.brain.controls import WIRINGS, degree_matched, random_sparse
    from src.brain.reservoir import Reservoir, normalise_incoming
    HAVE = True
except ImportError:  # the system python has no numpy; run these with the project's venv
    HAVE = False


def ring_with_chords(n, seed=0, extra=3):
    rng = np.random.default_rng(seed)
    rows = list(range(n)) + list(rng.integers(0, n, n * extra))
    cols = [(i + 1) % n for i in range(n)] + list(rng.integers(0, n, n * extra))
    data = rng.integers(1, 20, len(rows)).astype(np.float32)
    return sp.coo_matrix((data, (rows, cols)), shape=(n, n)).tocsr()


def write_csv(path, rows):
    with gzip.open(path, "wt", encoding="utf-8") as handle:
        handle.write("pre_root_id,post_root_id,neuropil,syn_count,nt_type\n")
        for pre, post, neuropil, count in rows:
            handle.write(f"{pre},{post},{neuropil},{count},ACH\n")


@unittest.skipUnless(HAVE, "numpy/scipy/pandas ausentes (use venv/bin/python)")
class ReservoirTests(unittest.TestCase):
    def test_incoming_weights_are_normalised_per_neuron(self):
        m = normalise_incoming(ring_with_chords(50))
        np.testing.assert_allclose(np.asarray(m.sum(axis=1)).ravel(), 1.0, rtol=1e-5)
        with self.assertRaises(ValueError):
            normalise_incoming(sp.csr_matrix(np.array([[0, 1], [0, 0]], dtype=np.float32)))  # neuron 0 has no input

    def test_runs_are_deterministic_bounded_and_reset_clears_the_state(self):
        a, b = Reservoir(ring_with_chords(80), gain=1.0), Reservoir(ring_with_chords(80), gain=1.0)
        idx, vals = np.array([3, 9]), np.array([2.0, 2.0], dtype=np.float32)
        for step in range(30):
            a.step(idx, vals), b.step(idx, vals)
        np.testing.assert_array_equal(a.state, b.state)
        self.assertLess(np.abs(a.state).max(), 1.0)
        a.reset()
        self.assertEqual(float(np.abs(a.state).max()), 0.0)

    def test_an_input_reaches_downstream_neurons_and_fades_at_gain_below_one(self):
        n = 60
        ring = sp.coo_matrix((np.ones(n, dtype=np.float32), (np.arange(n), (np.arange(n) + 1) % n)), shape=(n, n)).tocsr()
        net = Reservoir(ring, gain=0.9, leak=1.0, inhibition=0.0)
        net.step(np.array([0]), np.array([1.0], dtype=np.float32))
        for _ in range(5):
            net.step()
        self.assertGreater(float(net.state[5]), 0.1, "the pulse travelled along the arrow 0 -> 1 -> ... -> 5")
        self.assertAlmostEqual(float(net.state[30]), 0.0, places=6, msg="and has not reached far-away neurons yet")
        for _ in range(400):
            net.step()
        self.assertLess(float(np.abs(net.state).max()), 1e-3, "gain < 1: the activity fades away")

    def test_global_inhibition_lowers_the_mean_activity(self):
        results = {}
        for inhibition in (0.0, 1.0):
            net = Reservoir(ring_with_chords(120, seed=2), gain=1.3, inhibition=inhibition)
            for _ in range(60):
                net.step(np.array([1, 2, 3]), np.full(3, 2.0, dtype=np.float32))
            results[inhibition] = float(net.state.mean())
        self.assertLess(results[1.0], results[0.0])

    def test_parameter_validation(self):
        for bad in ({"leak": 0}, {"leak": 1.5}, {"gain": 0}, {"inhibition": -1}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                Reservoir(ring_with_chords(10), **bad)
        with self.assertRaises(ValueError):
            Reservoir(sp.csr_matrix((3, 4), dtype=np.float32))


@unittest.skipUnless(HAVE, "numpy/scipy/pandas ausentes (use venv/bin/python)")
class ControlTests(unittest.TestCase):
    def test_flywire_is_the_real_matrix_and_controls_are_deterministic(self):
        m = ring_with_chords(200)
        self.assertIs(WIRINGS["flywire"](m, 0), m)
        for name in ("random", "degree"):
            a, b, c = WIRINGS[name](m, 5), WIRINGS[name](m, 5), WIRINGS[name](m, 6)
            self.assertEqual((a != b).nnz, 0)
            self.assertGreater((a != c).nnz, 0)

    def test_degree_matched_keeps_every_out_strength_and_the_weight_total(self):
        m = ring_with_chords(300, seed=1)
        d = degree_matched(m, 3)
        np.testing.assert_allclose(np.asarray(d.sum(axis=1)).ravel(), np.asarray(m.sum(axis=1)).ravel(), rtol=1e-5)
        self.assertAlmostEqual(float(d.sum()), float(m.sum()), places=0)
        self.assertGreater(d.nnz, 0.97 * m.nnz)
        self.assertGreater((d != m).nnz, 0.5 * m.nnz, "the specific wiring is destroyed")
        self.assertEqual(len(np.unique(d.tocoo().col)), 300, "everyone still has an input")

    def test_random_sparse_keeps_size_and_weight_distribution_but_not_the_wiring(self):
        m = ring_with_chords(300, seed=1)
        r = random_sparse(m, 3)
        self.assertEqual(r.shape, m.shape)
        self.assertGreater(r.nnz, 0.97 * m.nnz)
        self.assertEqual(sorted(r.data.round().tolist())[:5], sorted(m.data.round().tolist())[:5])
        self.assertGreater((r != m).nnz, 0.9 * m.nnz)
        self.assertEqual(len(np.unique(r.tocoo().col)), 300)


@unittest.skipUnless(HAVE, "numpy/scipy/pandas ausentes (use venv/bin/python)")
class ConnectomeLoaderTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.dir = Path(temporary.name)
        self.csv = self.dir / "connections.csv.gz"
        # cycle 11 -> 12 -> 13 -> 11 (the strong core), a tail 13 -> 14, and a pair split over two neuropils
        write_csv(self.csv, [(11, 12, "A", 3), (12, 13, "A", 4), (13, 11, "B", 5), (13, 14, "A", 2), (11, 12, "B", 7)])
        self.manifest = self.dir / "manifest.json"
        self.manifest.write_text(json.dumps({"connections_princeton": {"sha256": sha256_file(self.csv)}}), encoding="utf-8")

    def test_pairs_are_summed_over_neuropils_and_the_strong_core_is_the_cycle(self):
        matrix, ids, stats = build_adjacency(self.csv)
        self.assertEqual(stats, {"rawRows": 5, "neurons": 4, "directedPairs": 4, "synapses": 21})
        self.assertEqual(matrix[0, 1], 10, "3 + 7 synapses of the same pair in two neuropils")
        core, core_ids, components = strong_core(matrix, ids)
        self.assertEqual(sorted(core_ids.tolist()), [11, 12, 13])
        self.assertEqual((core.shape, core.nnz, components), ((3, 3), 3, 2))

    def test_core_is_cached_and_the_cache_is_ignored_when_the_dataset_hash_changes(self):
        cache = self.dir / "core.npz"
        first = load_core(self.csv, self.manifest, cache)
        self.assertEqual((first.stats["coreNeurons"], first.stats["corePairs"]), (3, 3))
        self.assertTrue(cache.is_file())
        self.csv.unlink()  # a cache hit must not need the CSV at all
        again = load_core(self.csv, self.manifest, cache)
        self.assertEqual(again.matrix.nnz, first.matrix.nnz)
        self.manifest.write_text(json.dumps({"connections_princeton": {"sha256": "0" * 64}}), encoding="utf-8")
        with self.assertRaises(FileNotFoundError):
            load_core(self.csv, self.manifest, cache)  # stale cache refused, tries to rebuild from the (missing) CSV

    def test_a_csv_that_differs_from_the_audited_one_is_refused(self):
        self.manifest.write_text(json.dumps({"connections_princeton": {"sha256": "f" * 64}}), encoding="utf-8")
        with self.assertRaisesRegex(ConnectomeError, "SHA-256"):
            load_core(self.csv, self.manifest, self.dir / "x.npz")

    def test_malformed_data_is_refused(self):
        bad = self.dir / "bad.csv.gz"
        write_csv(bad, [(1, 2, "A", 0)])
        with self.assertRaises(ConnectomeError):
            build_adjacency(bad)
        write_csv(bad, [(0, 2, "A", 3)])
        with self.assertRaises(ConnectomeError):
            build_adjacency(bad)

    @unittest.skipUnless(HAVE and RAW.is_file(), "dados brutos ausentes")
    def test_the_real_audited_dataset_gives_the_documented_numbers(self):
        core = load_core()
        self.assertEqual(core.source_sha256, expected_sha256(MANIFEST))
        s = core.stats
        self.assertEqual((s["rawRows"], s["neurons"], s["directedPairs"], s["synapses"]), (5342446, 138584, 3732460, 50666648))
        self.assertEqual((s["coreNeurons"], s["corePairs"], s["coreSynapses"]), (127536, 3667720, 49342784))
        self.assertEqual(core.matrix.shape, (127536, 127536))


if __name__ == "__main__":
    unittest.main()
