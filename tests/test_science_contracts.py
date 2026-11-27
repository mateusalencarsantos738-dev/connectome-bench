import unittest

from src.science.contracts import Dataset, Model, Run, canonical_hash


HASH = "a" * 64


def dataset():
    return {"dataset_id": "d", "contract_version": "1.0", "name": "FAFB", "snapshot": "783",
            "organism": "Drosophila", "license": {"status": "UNKNOWN"},
            "artifacts": [{"artifact_id": "a", "path": "a.csv.gz", "format": "csv", "compression": "gzip",
                           "columns": {"root_id": "uint64"}, "sha256": HASH, "size_bytes": 10, "data_row_count": 1}]}


def dataset_11():
    d = dataset()
    d["contract_version"] = "1.1"
    d["license"] = {"status": "VERIFIED", "name": "CC BY-NC 4.0",
                    "url": "https://creativecommons.org/licenses/by-nc/4.0/",
                    "evidence": "official guidelines", "artifacts": {"a": {
                        "status": "VERIFIED", "name": "CC BY-NC 4.0",
                        "url": "https://creativecommons.org/licenses/by-nc/4.0/",
                        "evidence": "matched official object", "checked_at": "2026-10-09"}}}
    d["artifact_provenance"] = {"a": {
        "official_object_url": "https://storage.googleapis.com/flywire-data/codex/data/fafb/783/a.csv.gz",
        "official_size_bytes": 10, "official_md5": "b" * 32,
        "checked_at": "2026-10-09", "identity_status": "VERIFIED_CURRENT_OBJECT",
        "historical_acquisition_status": "UNVERIFIED", "documented_request": {"dataset": "fafb"}}}
    return d


def model():
    return {"model_id": "m", "contract_version": "1.0", "model_version": "0.1", "family": "test",
            "description": "test model", "hypotheses": ["testable"],
            "parameters": [{"name": "tau", "value": 2, "unit": "ms", "origin": "assumed"}]}


def run():
    config = {"dt": 1, "seed": 3}
    return {"run_id": "r", "contract_version": "1.0", "created_at": "2026-10-09T00:00:00Z",
            "status": "planned", "dataset_id": "d", "dataset_snapshot": "783",
            "dataset_artifact_hashes": {"a": HASH}, "model_id": "m", "model_version": "0.1",
            "configuration": config, "configuration_sha256": canonical_hash(config), "code_version": "0.1"}


class ContractTests(unittest.TestCase):
    def test_dataset_valid_and_unknown_license(self):
        self.assertEqual(Dataset.from_dict(dataset()).license["status"], "UNKNOWN")

    def test_dataset_11_license_and_provenance(self):
        d = Dataset.from_dict(dataset_11())
        self.assertEqual(d.license["artifacts"]["a"]["status"], "VERIFIED")
        self.assertEqual(d.artifact_provenance["a"]["historical_acquisition_status"], "UNVERIFIED")

    def test_dataset_11_bad_provenance(self):
        d = dataset_11()
        d["artifact_provenance"]["a"]["official_md5"] = "wrong"
        with self.assertRaisesRegex(ValueError, "official_md5"):
            Dataset.from_dict(d)

    def test_dataset_11_unknown_historical_status(self):
        d = dataset_11()
        d["artifact_provenance"]["a"]["historical_acquisition_status"] = "probably"
        with self.assertRaisesRegex(ValueError, "historical_acquisition_status"):
            Dataset.from_dict(d)

    def test_dataset_10_rejects_new_fields(self):
        d = dataset_11()
        d["contract_version"] = "1.0"
        with self.assertRaisesRegex(ValueError, "requires 1.1"):
            Dataset.from_dict(d)

    def test_verified_artifact_requires_evidence(self):
        d = dataset_11()
        del d["license"]["artifacts"]["a"]["evidence"]
        with self.assertRaisesRegex(ValueError, "verified license requires"):
            Dataset.from_dict(d)

    def test_dataset_id_missing(self):
        d = dataset(); del d["dataset_id"]
        with self.assertRaisesRegex(ValueError, "dataset_id"):
            Dataset.from_dict(d)

    def test_snapshot_invalid(self):
        d = dataset(); d["snapshot"] = "latest"
        with self.assertRaisesRegex(ValueError, "snapshot"):
            Dataset.from_dict(d)

    def test_hash_invalid(self):
        d = dataset(); d["artifacts"][0]["sha256"] = "wrong"
        with self.assertRaisesRegex(ValueError, "artifact.sha256"):
            Dataset.from_dict(d)

    def test_schema_invalid(self):
        d = dataset(); d["artifacts"][0]["columns"] = {"root_id": "float"}
        with self.assertRaisesRegex(ValueError, "artifact.columns"):
            Dataset.from_dict(d)

    def test_unknown_field_rejected(self):
        d = dataset(); d["typo"] = 1
        with self.assertRaisesRegex(ValueError, "typo"):
            Dataset.from_dict(d)

    def test_model_valid(self):
        self.assertEqual(Model.from_dict(model()).model_id, "m")

    def test_model_and_run_accept_11(self):
        m = model(); m["contract_version"] = "1.1"
        r = run(); r["contract_version"] = "1.1"
        self.assertEqual(Model.from_dict(m).contract_version, "1.1")
        self.assertEqual(Run.from_dict(r).contract_version, "1.1")

    def test_model_unit_required(self):
        m = model(); del m["parameters"][0]["unit"]
        with self.assertRaisesRegex(ValueError, "unit"):
            Model.from_dict(m)

    def test_model_origin_invalid(self):
        m = model(); m["parameters"][0]["origin"] = "guessed"
        with self.assertRaisesRegex(ValueError, "origin"):
            Model.from_dict(m)

    def test_run_valid(self):
        r = Run.from_dict(run())
        self.assertEqual(r.status, "planned")
        r.validate_references(Dataset.from_dict(dataset()), Model.from_dict(model()))

    def test_run_missing_reference(self):
        r = run(); r["dataset_artifact_hashes"] = {}
        with self.assertRaisesRegex(ValueError, "dataset_artifact_hashes"):
            Run.from_dict(r)

    def test_run_unresolved_reference(self):
        r = run(); r["dataset_artifact_hashes"] = {"missing": HASH}
        with self.assertRaisesRegex(ValueError, "missing: artifact reference not found"):
            Run.from_dict(r).validate_references(Dataset.from_dict(dataset()), Model.from_dict(model()))

    def test_run_config_hash_mismatch(self):
        r = run(); r["configuration"]["dt"] = 2
        with self.assertRaisesRegex(ValueError, "configuration_sha256"):
            Run.from_dict(r)


if __name__ == "__main__":
    unittest.main()
