"""Streaming, read-only audit of the legacy Codex manifest and local CSV files."""
from __future__ import annotations

import csv
import gzip
import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .contracts import Artifact, Dataset

SCHEMAS = {
    "connections_princeton": {"pre_root_id": "uint64", "post_root_id": "uint64",
                              "neuropil": "text", "syn_count": "positive_int", "nt_type": "optional_text"},
    "consolidated_cell_types": {"root_id": "uint64", "primary_type": "optional_text",
                                "additional_type(s)": "optional_text"},
}


@dataclass
class Finding:
    severity: str
    subject: str
    message: str


@dataclass
class Report:
    findings: list[Finding] = field(default_factory=list)
    artifacts: dict[str, dict[str, Any]] = field(default_factory=dict)
    coverage: dict[str, Any] = field(default_factory=dict)

    def add(self, severity: str, subject: str, message: str) -> None:
        self.findings.append(Finding(severity, subject, message))

    @property
    def failed(self) -> bool:
        return any(f.severity == "FAIL" for f in self.findings)

    def render(self) -> str:
        lines = [f"{f.severity} {f.subject}: {f.message}" for f in self.findings]
        for key, value in self.artifacts.items():
            lines.append(f"INFO {key}.observed: {json.dumps(value, sort_keys=True)}")
        if self.coverage:
            lines.append(f"INFO coverage: {json.dumps(self.coverage, sort_keys=True)}")
        lines.append(f"INFO audit: {'FAIL' if self.failed else 'PASS with documentary warnings if present'}")
        return "\n".join(lines)


def _positive_id(value: str) -> bool:
    return value.isascii() and value.isdecimal() and int(value) > 0 and int(value) <= 2**64 - 1


def _scan_csv(path: Path, artifact: Artifact, report: Report) -> tuple[dict, set[int]]:
    observed: dict[str, Any] = {"rows": 0, "missing": Counter(), "invalid": Counter()}
    ids: set[int] = set()
    pre_ids: set[int] = set()
    post_ids: set[int] = set()
    duplicates = 0
    syn_sum = 0
    syn_min: int | None = None
    syn_max: int | None = None
    syn_bins = Counter()
    opener = gzip.open if artifact.compression == "gzip" else open
    try:
        with opener(path, "rt", encoding="utf-8", newline="") as stream:
            reader = csv.DictReader(stream)
            actual = reader.fieldnames
            if not actual:
                report.add("FAIL", artifact.artifact_id, "CSV header missing or empty")
                return observed, ids
            observed["columns"] = actual
            if len(actual) != len(set(actual)) or None in actual:
                report.add("FAIL", artifact.artifact_id, "CSV duplicate or invalid header columns")
                return observed, ids
            missing_cols = set(artifact.columns) - set(actual)
            if missing_cols:
                report.add("FAIL", artifact.artifact_id, f"missing columns: {sorted(missing_cols)}")
                return observed, ids
            if actual != list(artifact.columns):
                report.add("WARN", artifact.artifact_id, "CSV column order or additional columns differ from manifest")
            for row in reader:
                observed["rows"] += 1
                n = observed["rows"]
                if None in row:
                    observed["invalid"]["column_count"] += 1
                    continue
                valid_ids: dict[str, int] = {}
                for col, kind in artifact.columns.items():
                    value = row.get(col)
                    if value is None or value.strip() == "":
                        observed["missing"][col] += 1
                        continue
                    if kind == "uint64":
                        if _positive_id(value):
                            valid_ids[col] = int(value)
                        else:
                            observed["invalid"][col] += 1
                    elif kind == "positive_int":
                        if not value.isascii() or not value.isdecimal() or int(value) <= 0:
                            observed["invalid"][col] += 1
                        else:
                            syn = int(value)
                            syn_sum += syn
                            syn_min = syn if syn_min is None else min(syn_min, syn)
                            syn_max = syn if syn_max is None else max(syn_max, syn)
                            band = "1" if syn == 1 else "2-4" if syn < 5 else "5-9" if syn < 10 else "10-49" if syn < 50 else "50-99" if syn < 100 else "100+"
                            syn_bins[band] += 1
                if artifact.artifact_id == "connections_princeton":
                    if "pre_root_id" in valid_ids:
                        pre_ids.add(valid_ids["pre_root_id"])
                    if "post_root_id" in valid_ids:
                        post_ids.add(valid_ids["post_root_id"])
                elif artifact.artifact_id == "consolidated_cell_types" and "root_id" in valid_ids:
                    root = valid_ids["root_id"]
                    if root in ids:
                        duplicates += 1
                    ids.add(root)
            if artifact.artifact_id == "connections_princeton":
                ids = pre_ids | post_ids
                observed.update(unique_pre=len(pre_ids), unique_post=len(post_ids), unique_neurons=len(ids),
                                syn_count_sum=syn_sum, syn_count_min=syn_min, syn_count_max=syn_max,
                                syn_count_row_distribution=dict(syn_bins))
            else:
                observed.update(unique_root_ids=len(ids), duplicate_root_ids=duplicates)
    except (OSError, EOFError, UnicodeError, csv.Error) as exc:
        report.add("FAIL", artifact.artifact_id, f"CSV/compression unreadable or truncated: {type(exc).__name__}: {exc}")
        return observed, ids
    observed["missing"] = dict(observed["missing"])
    observed["invalid"] = dict(observed["invalid"])
    if artifact.data_row_count is not None and observed["rows"] != artifact.data_row_count:
        report.add("FAIL", artifact.artifact_id, f"data_row_count expected {artifact.data_row_count}, observed {observed['rows']}")
    else:
        report.add("PASS", artifact.artifact_id, f"data rows {observed['rows']}")
    if observed["rows"] == 0:
        report.add("FAIL", artifact.artifact_id, "empty CSV")
    for col, count in observed["invalid"].items():
        if count:
            report.add("FAIL", artifact.artifact_id, f"invalid {col}: {count}")
    for col, count in observed["missing"].items():
        kind = artifact.columns[col]
        if kind == "optional_text":
            report.add("INFO", artifact.artifact_id, f"missing optional {col}: {count}")
        else:
            report.add("FAIL", artifact.artifact_id, f"missing required {col}: {count}")
    if duplicates:
        report.add("WARN", artifact.artifact_id, f"duplicate root_id rows: {duplicates}; classification ambiguity requires review")
    return observed, ids


def _safe_path(raw_root: Path, supplied: str, filename: str) -> Path:
    # Legacy manifests store an absolute path. It is accepted only if it names
    # the same file within this explicitly supplied data root.
    if not isinstance(supplied, str) or not supplied or not isinstance(filename, str):
        raise ValueError("path/filename missing")
    if Path(filename).name != filename or filename in {".", ".."}:
        raise ValueError("filename must be a basename")
    root = raw_root.resolve()
    candidate = Path(supplied)
    if not candidate.is_absolute():
        candidate = root / candidate
    if candidate.resolve() != (root / filename).resolve() or candidate.resolve().parent != root:
        raise ValueError("path escapes authorized raw root or conflicts with filename")
    return candidate


def audit(manifest_path: Path, raw_root: Path, metadata: dict | None = None) -> Report:
    report = Report()
    try:
        with open(manifest_path, encoding="utf-8") as stream:
            manifest = json.load(stream)
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        report.add("FAIL", "manifest", f"cannot read JSON: {type(exc).__name__}: {exc}")
        return report
    if not isinstance(manifest, dict):
        report.add("FAIL", "manifest", "top-level JSON must be an object")
        return report
    products = {k: v for k, v in manifest.items() if not k.startswith("_")}
    if not products:
        report.add("FAIL", "manifest", "no artifacts declared")
        return report
    if metadata is None:
        metadata = {"dataset_id": "flywire-fafb", "contract_version": "1.0", "name": "FlyWire FAFB",
                    "snapshot": "783", "organism": "Drosophila melanogaster", "license": {"status": "UNKNOWN"}}
    artifacts = []
    paths = {}
    for product, item in products.items():
        if product not in SCHEMAS:
            report.add("FAIL", product, "unsupported artifact; no verified schema")
            continue
        if not isinstance(item, dict):
            report.add("FAIL", product, "manifest artifact must be object")
            continue
        try:
            if item.get("data_product") != product or item.get("dataset") != "FAFB" or item.get("version") != "783":
                raise ValueError("dataset/version/data_product contradiction")
            if not isinstance(item.get("columns"), list) or item["columns"] != list(SCHEMAS[product]):
                raise ValueError("columns disagree with inspected artifact schema")
            if "row_count_raw" in item and item["row_count_raw"] != item.get("data_row_count", -2) + 1:
                raise ValueError("row_count_raw disagrees with data_row_count + header")
            path = _safe_path(raw_root, item.get("path"), item.get("filename"))
            artifact = Artifact.from_dict({"artifact_id": product, "path": item["path"], "format": "csv",
                                           "compression": "gzip" if item["filename"].endswith(".gz") else "none",
                                           "columns": SCHEMAS[product], "size_bytes": item.get("size_bytes"),
                                           "sha256": item.get("sha256"), "data_row_count": item.get("data_row_count"),
                                           "provenance_id": item.get("data_product"), "artifact_version": item.get("version")})
            artifacts.append(artifact)
            paths[product] = path
            if not item.get("url_base"):
                report.add("WARN", product, "source URL absent from manifest")
            if not item.get("validated_timestamp"):
                report.add("WARN", product, "manifest validation timestamp absent")
        except (ValueError, TypeError) as exc:
            report.add("FAIL", product, f"manifest contract: {exc}")
    if not artifacts:
        return report
    try:
        dataset = Dataset.from_dict({**metadata, "artifacts": [a.__dict__ for a in artifacts]})
        report.add("PASS", "dataset.contract", f"{dataset.dataset_id} snapshot {dataset.snapshot} v{dataset.contract_version}")
    except (ValueError, TypeError) as exc:
        report.add("FAIL", "dataset.contract", str(exc))
        return report
    license_info = dataset.license
    if license_info["status"] != "VERIFIED":
        report.add("WARN", "license", f"{license_info['status']}: artifact-specific terms, attribution and redistribution unverified")
    elif not all(license_info.get("artifacts", {}).get(a.artifact_id, {}).get("status") == "VERIFIED" for a in artifacts):
        report.add("WARN", "license", "dataset license verified but some artifact licenses lack verification")
    else:
        report.add("PASS", "license", f"{license_info['name']}: each artifact has documented evidence")
    if not dataset.source_url or not dataset.publication_doi:
        report.add("WARN", "provenance", "official source URL or publication DOI missing")
    if not dataset.transformations:
        report.add("WARN", "transformations", "historical export pipeline version and parameters not documented")
    if any(p.get("historical_acquisition_status") == "UNVERIFIED" for p in dataset.artifact_provenance.values()):
        report.add("WARN", "provenance", "historical acquisition command, time or exporter version unverified")
    for t in dataset.transformations:
        if not t.get("parameters") or not t.get("tool_version") or not t.get("rule"):
            report.add("WARN", "transformations", f"{t['id']}: parameters, rule or tool version incomplete")
    all_ids: dict[str, set[int]] = {}
    for artifact in artifacts:
        product = artifact.artifact_id
        path = paths[product]
        try:
            if not path.is_file():
                report.add("FAIL", product, "file missing or not a regular file")
                continue
            size = path.stat().st_size
            digest = hashlib.sha256()
            md5 = hashlib.md5(usedforsecurity=False)
            with path.open("rb") as stream:
                for block in iter(lambda: stream.read(1024 * 1024), b""):
                    digest.update(block)
                    md5.update(block)
            observed_hash = digest.hexdigest()
            report.artifacts[product] = {"size_bytes": size, "sha256": observed_hash}
            reference = dataset.artifact_provenance.get(product)
            if reference:
                if size == reference["official_size_bytes"] and md5.hexdigest() == reference["official_md5"]:
                    report.add("PASS", product, f"bytes match official Codex object metadata recorded {reference['checked_at']} by size and MD5")
                else:
                    report.add("FAIL", product, "bytes differ from recorded official Codex object size or MD5")
            for label, expected, observed in (("size_bytes", artifact.size_bytes, size), ("sha256", artifact.sha256, observed_hash)):
                if expected is None:
                    report.add("WARN", product, f"{label}: no reference in manifest")
                else:
                    report.add("PASS" if expected == observed else "FAIL", product,
                               f"{label}: expected {expected}, observed {observed}")
            stats, ids = _scan_csv(path, artifact, report)
            report.artifacts[product].update(stats)
            all_ids[product] = ids
            if "columns" in stats:
                report.add("PASS", product, "gzip/CSV readable through end; schema checked")
        except (OSError, PermissionError) as exc:
            report.add("FAIL", product, f"file unreadable: {type(exc).__name__}: {exc}")
    if set(SCHEMAS) <= all_ids.keys():
        neurons = all_ids["connections_princeton"]
        annotated = all_ids["consolidated_cell_types"]
        report.coverage = {"connection_neurons": len(neurons), "annotated_connection_neurons": len(neurons & annotated),
                           "unannotated_connection_neurons": len(neurons - annotated),
                           "annotation_coverage_fraction": len(neurons & annotated) / len(neurons) if neurons else None}
        report.add("INFO", "coverage", "exact unique root_id set intersection; annotation absence is not a file-integrity failure")
    return report
