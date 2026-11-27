import gzip
import hashlib
import tempfile
import unittest
from pathlib import Path

from src.science.connectivity import analyze


class ConnectivityTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        self.connections = root / "connections.csv.gz"
        self.annotations = root / "types.csv.gz"
        with gzip.open(self.connections, "wt", encoding="utf-8") as stream:
            stream.write("pre_root_id,post_root_id,neuropil,syn_count,nt_type\n")
            stream.write("1,2,A,2,ACH\n1,2,B,3,ACH\n2,1,A,1,GABA\n")
            stream.write("3,2,A,4,ACH\n3,2,A,1,ACH\n")
        with gzip.open(self.annotations, "wt", encoding="utf-8") as stream:
            stream.write("root_id,primary_type,additional_type(s)\n1,T,\n2,,\n4,U,\n")

    def test_coverage_and_distinct_pair_semantics(self):
        result = analyze(self.connections, self.annotations, threshold=5)
        self.assertEqual((result["connection_ids"], result["annotation_ids"],
                          result["shared_ids"], result["only_connection_ids"],
                          result["only_annotation_ids"]), (3, 3, 2, 1, 1))
        self.assertEqual(result["annotation_optional_empty"],
                         {"primary_type": 1, "additional_type(s)": 3})
        self.assertEqual((result["missing_annotation_pre_rows"],
                          result["missing_annotation_post_rows"],
                          result["missing_annotation_either_rows"]), (2, 0, 2))
        self.assertEqual((result["missing_annotation_pre_only_ids"],
                          result["missing_annotation_post_only_ids"],
                          result["missing_annotation_both_sides_ids"]), (1, 0, 0))
        self.assertEqual((result["connection_rows"], result["distinct_pre_post_neuropil_triples"],
                          result["distinct_directed_pairs"], result["reciprocal_unordered_pair_count"]),
                         (5, 4, 3, 1))
        self.assertEqual(result["duplicate_triple_rows"], 1)
        self.assertEqual(result["directed_pairs_sum_at_least_threshold"], 2)
        self.assertEqual(result["syn_count_sum"], 11)
        self.assertEqual(result["pair_syn_count_sum"], 11)
        self.assertEqual(result["pair_syn_count_min"], 1)
        self.assertAlmostEqual(result["annotation_id_coverage"], 2 / 3)
        self.assertAlmostEqual(result["annotation_synapse_coverage_both_endpoints"], 6 / 11)

    def test_threshold_changes_only_pair_selection(self):
        result = analyze(self.connections, self.annotations, threshold=1)
        self.assertEqual(result["directed_pairs_sum_at_least_threshold"], 3)
        self.assertEqual(result["distinct_directed_pairs"], 3)

    def test_inputs_remain_unchanged(self):
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                  for p in (self.connections, self.annotations)}
        analyze(self.connections, self.annotations)
        after = {p.name: hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in (self.connections, self.annotations)}
        self.assertEqual(before, after)
        self.assertEqual(set(before), {p.name for p in self.connections.parent.iterdir()})

    def test_invalid_threshold(self):
        with self.assertRaisesRegex(ValueError, "threshold"):
            analyze(self.connections, self.annotations, threshold=0)
