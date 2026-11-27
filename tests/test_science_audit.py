import gzip
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from src.science.audit import audit, SCHEMAS


class AuditTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.raw = self.root / "raw"
        self.raw.mkdir()
        self.manifest = self.root / "manifest.json"
        self.products = {}
        self.add("connections_princeton", "pre_root_id,post_root_id,neuropil,syn_count,nt_type\n1,2,ME_L,3,GABA\n")
        self.add("consolidated_cell_types", "root_id,primary_type,additional_type(s)\n1,T4,\n2,,\n")
        self.save()

    def add(self, name, contents):
        path = self.raw / f"{name}.csv.gz"
        with gzip.open(path, "wb") as stream:
            stream.write(contents.encode())
        data = path.read_bytes()
        self.products[name] = {"dataset": "FAFB", "version": "783", "data_product": name,
                               "filename": path.name, "path": str(path), "columns": list(SCHEMAS[name]),
                               "size_bytes": len(data), "sha256": hashlib.sha256(data).hexdigest(),
                               "data_row_count": max(0, contents.count("\n") - 1), "row_count_raw": max(0, contents.count("\n"))}

    def save(self):
        self.manifest.write_text(json.dumps(self.products))

    def check(self, severity, fragment):
        report = audit(self.manifest, self.raw)
        self.assertTrue(any(f.severity == severity and fragment in f.message for f in report.findings), report.render())

    def rewrite_csv(self, name, contents):
        self.add(name, contents)
        self.save()

    def test_valid_and_read_only(self):
        before = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.raw.iterdir()}
        manifest_before = self.manifest.read_bytes()
        report = audit(self.manifest, self.raw)
        self.assertFalse(report.failed, report.render())
        self.assertEqual(report.coverage["annotation_coverage_fraction"], 1)
        self.assertEqual(before, {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in self.raw.iterdir()})
        self.assertEqual(manifest_before, self.manifest.read_bytes())
        self.assertEqual(len(before), len(list(self.raw.iterdir())))

    def test_missing_file(self):
        (self.raw / "connections_princeton.csv.gz").unlink()
        self.check("FAIL", "file missing")

    def test_size_mismatch(self):
        self.products["connections_princeton"]["size_bytes"] += 1; self.save()
        self.check("FAIL", "size_bytes")

    def test_hash_mismatch(self):
        self.products["connections_princeton"]["sha256"] = "b" * 64; self.save()
        self.check("FAIL", "sha256")

    def test_no_reference_hash_warns(self):
        del self.products["connections_princeton"]["sha256"]; self.save()
        self.check("WARN", "no reference")

    def test_bad_gzip(self):
        (self.raw / "connections_princeton.csv.gz").write_bytes(b"not gzip")
        self.check("FAIL", "CSV/compression")

    def test_truncated_gzip(self):
        path = self.raw / "connections_princeton.csv.gz"
        path.write_bytes(path.read_bytes()[:-5])
        self.check("FAIL", "CSV/compression")

    def test_invalid_json(self):
        self.manifest.write_text("{")
        self.check("FAIL", "cannot read JSON")

    def test_missing_header(self):
        self.rewrite_csv("connections_princeton", "")
        del self.products["connections_princeton"]["row_count_raw"]
        self.save()
        self.check("FAIL", "header missing")

    def test_missing_column(self):
        self.rewrite_csv("connections_princeton", "pre_root_id,post_root_id,neuropil,syn_count\n1,2,ME_L,3\n")
        self.check("FAIL", "missing columns")

    def test_invalid_type(self):
        self.rewrite_csv("connections_princeton", "pre_root_id,post_root_id,neuropil,syn_count,nt_type\n1,2,ME_L,bad,GABA\n")
        self.check("FAIL", "invalid syn_count")

    def test_row_count(self):
        self.products["connections_princeton"]["data_row_count"] += 1
        self.products["connections_princeton"]["row_count_raw"] += 1; self.save()
        self.check("FAIL", "data_row_count")

    def test_invalid_id(self):
        self.rewrite_csv("connections_princeton", "pre_root_id,post_root_id,neuropil,syn_count,nt_type\n-1,2,ME_L,3,GABA\n")
        self.check("FAIL", "invalid pre_root_id")

    def test_missing_required(self):
        self.rewrite_csv("connections_princeton", "pre_root_id,post_root_id,neuropil,syn_count,nt_type\n,2,ME_L,3,GABA\n")
        self.check("FAIL", "missing required pre_root_id")

    def test_duplicate_annotation(self):
        self.rewrite_csv("consolidated_cell_types", "root_id,primary_type,additional_type(s)\n1,T4,\n1,T5,\n")
        self.check("WARN", "duplicate root_id")

    def test_path_escape(self):
        self.products["connections_princeton"]["path"] = "../secret.csv.gz"; self.save()
        self.check("FAIL", "escapes authorized")

    def test_license_and_provenance(self):
        self.check("WARN", "artifact-specific terms")
        self.check("WARN", "official source URL")

    def test_official_object_identity_mismatch(self):
        name = "connections_princeton"
        item = self.products[name]
        meta = {"dataset_id": "d", "contract_version": "1.1", "name": "d", "snapshot": "783",
                "organism": "fly", "license": {"status": "UNVERIFIED"},
                "artifact_provenance": {name: {
                    "official_object_url": "https://storage.googleapis.com/flywire-data/codex/data/fafb/783/connections_princeton.csv.gz",
                    "official_size_bytes": item["size_bytes"], "official_md5": "0" * 32,
                    "checked_at": "2026-10-09", "identity_status": "VERIFIED_CURRENT_OBJECT",
                    "historical_acquisition_status": "UNVERIFIED", "documented_request": {}}}}
        report = audit(self.manifest, self.raw, meta)
        self.assertTrue(report.failed)
        self.assertIn("differ from recorded official Codex object", report.render())

    def test_transform_incomplete(self):
        meta = {"dataset_id": "d", "contract_version": "1.0", "name": "d", "snapshot": "783",
                "organism": "fly", "license": {"status": "UNKNOWN"},
                "transformations": [{"id": "t", "input": "a", "output": "b", "parameters": {}, "rule": ""}]}
        report = audit(self.manifest, self.raw, meta)
        self.assertIn("tool version incomplete", report.render())

    def test_empty_or_truncated(self):
        self.rewrite_csv("connections_princeton", "pre_root_id,post_root_id,neuropil,syn_count,nt_type\n")
        self.check("FAIL", "empty CSV")

    def test_no_acquisition_side_effects(self):
        self.products["connections_princeton"]["sha256"] = "b" * 64; self.save()
        before = self.manifest.read_bytes()
        audit(self.manifest, self.raw)
        self.assertEqual(self.manifest.read_bytes(), before)
        self.assertEqual(len(list(self.raw.iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
