"""Strict, dependency-free v1 contracts. Unknown fields are rejected."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any
import hashlib
import json
import re
from pathlib import Path
from urllib.parse import urlparse

VERSION = "1.1"
SUPPORTED_VERSIONS = {"1.0", "1.1"}
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
MD5 = re.compile(r"[0-9a-f]{32}\Z")
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]*\Z")


def _object(value: Any, label: str) -> dict:
    if not isinstance(value, dict):
        raise ValueError(f"{label}: expected object")
    return value


def _fields(value: dict, label: str, required: set[str], allowed: set[str]) -> None:
    missing, unknown = required - value.keys(), value.keys() - allowed
    if missing:
        raise ValueError(f"{label}: missing {', '.join(sorted(missing))}")
    if unknown:
        raise ValueError(f"{label}: unknown {', '.join(sorted(unknown))}")


def _string(value: Any, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label}: expected nonempty string")
    return value


def _id(value: Any, label: str) -> str:
    value = _string(value, label)
    if not ID.fullmatch(value):
        raise ValueError(f"{label}: invalid identifier")
    return value


def _version(value: Any, label: str = "contract_version") -> str:
    if value not in SUPPORTED_VERSIONS:
        raise ValueError(f"{label}: unsupported version {value!r}; expected one of {sorted(SUPPORTED_VERSIONS)}")
    return value


def _hash(value: Any, label: str) -> str:
    if not isinstance(value, str) or not SHA256.fullmatch(value):
        raise ValueError(f"{label}: expected lowercase SHA-256 hex digest")
    return value


def _count(value: Any, label: str) -> int:
    if type(value) is not int or value < 0:
        raise ValueError(f"{label}: expected nonnegative integer")
    return value


def _list(value: Any, label: str) -> list:
    if not isinstance(value, list):
        raise ValueError(f"{label}: expected list")
    return value


def canonical_hash(config: dict) -> str:
    _object(config, "configuration")
    return hashlib.sha256(json.dumps(config, sort_keys=True, separators=(",", ":"),
                                     allow_nan=False).encode()).hexdigest()


@dataclass(frozen=True)
class Artifact:
    artifact_id: str
    path: str
    format: str
    compression: str
    columns: dict[str, str]
    size_bytes: int | None = None
    sha256: str | None = None
    data_row_count: int | None = None
    provenance_id: str | None = None
    artifact_version: str | None = None

    @classmethod
    def from_dict(cls, value: dict) -> Artifact:
        v = _object(value, "artifact")
        required = {"artifact_id", "path", "format", "compression", "columns"}
        _fields(v, "artifact", required, set(cls.__dataclass_fields__))
        _id(v["artifact_id"], "artifact_id")
        _string(v["path"], "artifact.path")
        if v["format"] != "csv" or v["compression"] not in {"gzip", "none"}:
            raise ValueError("artifact.format/compression: only csv with gzip or none is supported")
        cols = _object(v["columns"], "artifact.columns")
        if not cols or any(not isinstance(k, str) or not k or t not in {"uint64", "positive_int", "text", "optional_text"} for k, t in cols.items()):
            raise ValueError("artifact.columns: invalid schema")
        for name in ("size_bytes", "data_row_count"):
            if v.get(name) is not None:
                _count(v[name], f"artifact.{name}")
        if v.get("sha256") is not None:
            _hash(v["sha256"], "artifact.sha256")
        return cls(**v)


@dataclass(frozen=True)
class Dataset:
    dataset_id: str
    contract_version: str
    name: str
    snapshot: str
    organism: str
    artifacts: tuple[Artifact, ...]
    license: dict
    source_url: str | None = None
    publication_doi: str | None = None
    sex: str | None = None
    anatomical_scope: str | None = None
    responsible_team: str | None = None
    acquisition_date: str | None = None
    references: tuple[str, ...] = ()
    transformations: tuple[dict, ...] = ()
    coverage_notes: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    artifact_provenance: dict[str, dict] = field(default_factory=dict)

    @classmethod
    def from_dict(cls, value: dict) -> Dataset:
        v = _object(value, "dataset")
        required = {"dataset_id", "contract_version", "name", "snapshot", "organism", "artifacts", "license"}
        _fields(v, "dataset", required, set(cls.__dataclass_fields__))
        _id(v["dataset_id"], "dataset_id")
        _version(v["contract_version"])
        for name in ("name", "snapshot", "organism"):
            _string(v[name], f"dataset.{name}")
        if not re.fullmatch(r"v?[0-9]+(?:[._-][0-9]+)*", v["snapshot"]):
            raise ValueError("dataset.snapshot: invalid version or snapshot")
        arts = tuple(Artifact.from_dict(x) for x in _list(v["artifacts"], "dataset.artifacts"))
        if not arts or len({a.artifact_id for a in arts}) != len(arts):
            raise ValueError("dataset.artifacts: empty or duplicate artifact_id")
        lic = _object(v["license"], "dataset.license")
        _fields(lic, "dataset.license", {"status"}, {"status", "name", "url", "evidence", "attribution", "redistribution", "limitations", "artifacts", "checked_at"})
        if lic["status"] not in {"VERIFIED", "PARTIALLY_VERIFIED", "UNVERIFIED", "UNKNOWN"}:
            raise ValueError("dataset.license.status: invalid state")
        if lic["status"] == "VERIFIED" and not all(lic.get(k) for k in ("name", "url", "evidence")):
            raise ValueError("dataset.license: verified license requires name, url and evidence")
        if v["contract_version"] == "1.0" and ("artifacts" in lic or "artifact_provenance" in v):
            raise ValueError("dataset.contract_version: artifact license/provenance requires 1.1")
        declared = {a.artifact_id for a in arts}
        artifact_licenses = lic.get("artifacts", {})
        _object(artifact_licenses, "dataset.license.artifacts")
        if set(artifact_licenses) - declared:
            raise ValueError("dataset.license.artifacts: unknown artifact reference")
        for key, record in artifact_licenses.items():
            label = f"dataset.license.artifacts.{key}"
            record = _object(record, label)
            _fields(record, label, {"status"}, {"status", "name", "url", "evidence", "checked_at", "attribution", "redistribution"})
            if record["status"] not in {"VERIFIED", "PARTIALLY_VERIFIED", "UNVERIFIED"}:
                raise ValueError(f"{label}.status: invalid state")
            if record["status"] == "VERIFIED" and not all(record.get(k) for k in ("name", "url", "evidence", "checked_at")):
                raise ValueError(f"{label}: verified license requires name, url, evidence and checked_at")
        provenance = _object(v.get("artifact_provenance", {}), "dataset.artifact_provenance")
        if set(provenance) - declared:
            raise ValueError("dataset.artifact_provenance: unknown artifact reference")
        for key, record in provenance.items():
            label = f"dataset.artifact_provenance.{key}"
            record = _object(record, label)
            _fields(record, label, {"official_object_url", "official_size_bytes", "official_md5", "checked_at", "identity_status", "historical_acquisition_status", "documented_request"},
                    {"official_object_url", "official_size_bytes", "official_md5", "checked_at", "identity_status", "historical_acquisition_status", "documented_request", "obtained_at", "tool_version", "export_parameters", "notes"})
            url = _string(record["official_object_url"], f"{label}.official_object_url")
            parsed = urlparse(url)
            if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
                raise ValueError(f"{label}.official_object_url: expected HTTPS source without credentials")
            if Path(parsed.path).name != Path(next(a.path for a in arts if a.artifact_id == key)).name:
                raise ValueError(f"{label}.official_object_url: artifact filename mismatch")
            _count(record["official_size_bytes"], f"{label}.official_size_bytes")
            if not isinstance(record["official_md5"], str) or not MD5.fullmatch(record["official_md5"]):
                raise ValueError(f"{label}.official_md5: invalid MD5")
            _string(record["checked_at"], f"{label}.checked_at")
            if record["identity_status"] not in {"VERIFIED_CURRENT_OBJECT", "PARTIALLY_VERIFIED", "UNVERIFIED"}:
                raise ValueError(f"{label}.identity_status: invalid")
            if record["historical_acquisition_status"] not in {"CONFIRMED", "UNVERIFIED"}:
                raise ValueError(f"{label}.historical_acquisition_status: invalid")
            _object(record["documented_request"], f"{label}.documented_request")
            if record.get("export_parameters") is not None:
                _object(record["export_parameters"], f"{label}.export_parameters")
            if record["official_size_bytes"] != next(a.size_bytes for a in arts if a.artifact_id == key) and record["identity_status"] == "VERIFIED_CURRENT_OBJECT":
                raise ValueError(f"{label}.official_size_bytes: contradicts artifact")
        for name in ("references", "transformations", "coverage_notes", "limitations"):
            if name in v:
                _list(v[name], f"dataset.{name}")
        transforms = v.get("transformations", [])
        for i, item in enumerate(transforms):
            t = _object(item, f"dataset.transformations[{i}]")
            _fields(t, f"dataset.transformations[{i}]", {"id", "input", "output", "parameters", "rule"},
                    {"id", "input", "output", "parameters", "rule", "tool_version", "date", "input_sha256", "output_sha256"})
            _id(t["id"], "transformation.id")
            _object(t["parameters"], "transformation.parameters")
        return cls(**{**v, "artifacts": arts, "references": tuple(v.get("references", [])),
                      "transformations": tuple(transforms), "coverage_notes": tuple(v.get("coverage_notes", [])),
                      "limitations": tuple(v.get("limitations", []))})

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Model:
    model_id: str
    contract_version: str
    model_version: str
    family: str
    description: str
    hypotheses: tuple[str, ...]
    parameters: tuple[dict, ...]
    references: tuple[str, ...] = ()
    formal_specification: str | None = None
    initial_conditions: dict = field(default_factory=dict)
    temporal_method: str | None = None
    integrator: str | None = None
    time_resolution: dict | None = None
    state_rules: str | None = None
    output_rules: str | None = None
    dependencies: tuple[str, ...] = ()
    limitations: tuple[str, ...] = ()
    validation_criteria: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, value: dict) -> Model:
        v = _object(value, "model")
        required = {"model_id", "contract_version", "model_version", "family", "description", "hypotheses", "parameters"}
        _fields(v, "model", required, set(cls.__dataclass_fields__))
        _id(v["model_id"], "model_id")
        _version(v["contract_version"])
        for name in ("model_version", "family", "description"):
            _string(v[name], f"model.{name}")
        params = _list(v["parameters"], "model.parameters")
        names = set()
        for i, p in enumerate(params):
            p = _object(p, f"model.parameters[{i}]")
            _fields(p, f"model.parameters[{i}]", {"name", "value", "origin"},
                    {"name", "value", "origin", "unit", "dimensionless", "source"})
            name = _id(p["name"], f"model.parameters[{i}].name")
            if name in names:
                raise ValueError(f"model.parameters[{i}].name: duplicate")
            names.add(name)
            if p["origin"] not in {"published", "measured", "fitted", "assumed", "free"}:
                raise ValueError(f"model.parameters[{i}].origin: invalid")
            if p.get("value") is not None and not p.get("unit") and p.get("dimensionless") is not True:
                raise ValueError(f"model.parameters[{i}].unit: required unless explicitly dimensionless")
            if p["origin"] in {"published", "measured"} and not p.get("source"):
                raise ValueError(f"model.parameters[{i}].source: required")
        if v.get("time_resolution") is not None:
            tr = _object(v["time_resolution"], "model.time_resolution")
            if not tr.get("unit") or type(tr.get("value")) not in (int, float) or tr["value"] <= 0:
                raise ValueError("model.time_resolution: positive value and unit required")
        for name in ("hypotheses", "references", "dependencies", "limitations", "validation_criteria"):
            if name in v:
                _list(v[name], f"model.{name}")
        return cls(**{**v, **{k: tuple(v.get(k, [])) for k in ("hypotheses", "parameters", "references", "dependencies", "limitations", "validation_criteria")}})

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass(frozen=True)
class Run:
    run_id: str
    contract_version: str
    created_at: str
    status: str
    dataset_id: str
    dataset_snapshot: str
    dataset_artifact_hashes: dict[str, str]
    model_id: str
    model_version: str
    configuration: dict
    configuration_sha256: str
    code_version: str
    git_revision: str | None = None
    environment: dict = field(default_factory=dict)
    hardware: dict = field(default_factory=dict)
    initial_conditions: dict = field(default_factory=dict)
    applied_parameters: dict = field(default_factory=dict)
    inputs: dict = field(default_factory=dict)
    temporal_conditions: dict = field(default_factory=dict)
    random_seed: int | None = None
    outputs: tuple[dict, ...] = ()
    metrics: tuple[dict, ...] = ()
    warnings: tuple[str, ...] = ()
    errors: tuple[str, ...] = ()
    reproducibility_limitations: tuple[str, ...] = ()

    @classmethod
    def from_dict(cls, value: dict) -> Run:
        v = _object(value, "run")
        required = {"run_id", "contract_version", "created_at", "status", "dataset_id", "dataset_snapshot",
                    "dataset_artifact_hashes", "model_id", "model_version", "configuration", "configuration_sha256", "code_version"}
        _fields(v, "run", required, set(cls.__dataclass_fields__))
        _id(v["run_id"], "run_id")
        _version(v["contract_version"])
        for name in ("dataset_id", "model_id"):
            _id(v[name], name)
        for name in ("dataset_snapshot", "model_version", "created_at", "code_version"):
            _string(v[name], f"run.{name}")
        if v["status"] not in {"planned", "running", "completed", "failed"}:
            raise ValueError("run.status: invalid")
        hashes = _object(v["dataset_artifact_hashes"], "run.dataset_artifact_hashes")
        if not hashes:
            raise ValueError("run.dataset_artifact_hashes: at least one reference required")
        for key, digest in hashes.items():
            _id(key, "run.dataset_artifact_hashes key")
            _hash(digest, f"run.dataset_artifact_hashes.{key}")
        _hash(v["configuration_sha256"], "run.configuration_sha256")
        if canonical_hash(v["configuration"]) != v["configuration_sha256"]:
            raise ValueError("run.configuration_sha256: does not match configuration")
        if v.get("random_seed") is not None:
            _count(v["random_seed"], "run.random_seed")
        for name in ("outputs", "metrics", "warnings", "errors", "reproducibility_limitations"):
            if name in v:
                _list(v[name], f"run.{name}")
        for i, metric in enumerate(v.get("metrics", [])):
            if not isinstance(metric, dict) or not all(metric.get(k) is not None for k in ("name", "value", "unit")):
                raise ValueError(f"run.metrics[{i}]: name, value and unit required")
        return cls(**{**v, **{k: tuple(v.get(k, [])) for k in ("outputs", "metrics", "warnings", "errors", "reproducibility_limitations")}})

    def to_dict(self) -> dict:
        return asdict(self)

    def validate_references(self, dataset: Dataset, model: Model) -> None:
        """Check resolved scientific references before a run is executed."""
        if self.dataset_id != dataset.dataset_id or self.dataset_snapshot != dataset.snapshot:
            raise ValueError("run.dataset_id/dataset_snapshot: dataset reference does not match")
        if self.model_id != model.model_id or self.model_version != model.model_version:
            raise ValueError("run.model_id/model_version: model reference does not match")
        known = {a.artifact_id: a.sha256 for a in dataset.artifacts}
        for key, digest in self.dataset_artifact_hashes.items():
            if key not in known or known[key] is None or known[key] != digest:
                raise ValueError(f"run.dataset_artifact_hashes.{key}: artifact reference not found or hash differs")
