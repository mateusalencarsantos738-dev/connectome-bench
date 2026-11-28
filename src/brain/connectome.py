"""Load the FlyWire FAFB v783 connectivity as a sparse matrix (read-only).

FACT (what the data is): `connections_princeton.csv.gz` lists, per neuropil, how many structural synapses
(`syn_count`) connect a pre-synaptic neuron to a post-synaptic one. It is a WIRING DIAGRAM: who connects to whom
and with how many synapses. It is not neural activity, and it does not say what any neuron does.

Definitions kept explicit (AGENTS.md rule 2): raw rows (5,342,446) -> unique directed neuron pairs (3,732,460, the
rows of one pair summed over neuropils) -> the strongly connected core (the largest set of neurons where every neuron
can reach every other following the arrows). `syn_count` is a structural weight, not signal traffic.

The loader checks the SHA-256 of the CSV against data/metadata/fafb_v783_manifest.json before building anything, never
writes to data/raw, and caches the core in data/processed (git-ignored). Run with the project's venv (numpy, scipy, pandas).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import scipy.sparse as sp
from scipy.sparse.csgraph import connected_components

ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw" / "connections_princeton.csv.gz"
MANIFEST = ROOT / "data" / "metadata" / "fafb_v783_manifest.json"
CACHE = ROOT / "data" / "processed" / "flywire_v783_core.npz"
CACHE_VERSION = 1
COLUMNS = ("pre_root_id", "post_root_id", "syn_count")


class ConnectomeError(RuntimeError):
    """The data does not match what was audited, or is malformed."""


@dataclass(frozen=True)
class Core:
    matrix: sp.csr_matrix      # [pre, post] -> structural synapses, float32, only neurons of the strongly connected core
    ids: np.ndarray            # FlyWire root_id of each row/column (int64)
    source_sha256: str
    stats: dict


def expected_sha256(manifest: Path = MANIFEST) -> str:
    return json.loads(Path(manifest).read_text(encoding="utf-8"))["connections_princeton"]["sha256"]


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def build_adjacency(csv_path: Path) -> tuple[sp.csr_matrix, np.ndarray, dict]:
    """All neurons: returns (A[pre, post] summed over neuropils, ids, raw/pair stats)."""
    frame = pd.read_csv(csv_path, usecols=list(COLUMNS), dtype={"pre_root_id": "int64", "post_root_id": "int64", "syn_count": "int64"})
    if frame.empty or (frame["syn_count"] <= 0).any() or (frame[["pre_root_id", "post_root_id"]] <= 0).any().any():
        raise ConnectomeError("CSV vazio ou com IDs/syn_count não positivos.")
    count = len(frame)
    ids, inverse = np.unique(np.concatenate([frame["pre_root_id"].to_numpy(), frame["post_root_id"].to_numpy()]), return_inverse=True)
    matrix = sp.coo_matrix((frame["syn_count"].to_numpy().astype(np.float32), (inverse[:count], inverse[count:])), shape=(len(ids), len(ids))).tocsr()
    stats = {"rawRows": count, "neurons": int(len(ids)), "directedPairs": int(matrix.nnz), "synapses": int(frame["syn_count"].sum())}
    return matrix, ids, stats


def strong_core(matrix: sp.csr_matrix, ids: np.ndarray) -> tuple[sp.csr_matrix, np.ndarray, int]:
    """Largest strongly connected component (every neuron reaches every other by following the arrows)."""
    components, labels = connected_components(matrix, directed=True, connection="strong")
    keep = np.flatnonzero(labels == np.bincount(labels).argmax())
    return matrix[keep][:, keep].tocsr(), ids[keep], int(components)


def load_core(raw: Path = RAW, manifest: Path = MANIFEST, cache: Path = CACHE, rebuild: bool = False) -> Core:
    expected = expected_sha256(manifest)
    cache = Path(cache)
    if cache.is_file() and not rebuild:
        with np.load(cache, allow_pickle=False) as data:
            if int(data["version"]) == CACHE_VERSION and str(data["sha256"]) == expected:
                matrix = sp.csr_matrix((data["data"], data["indices"], data["indptr"]), shape=tuple(data["shape"]))
                return Core(matrix, data["ids"], expected, json.loads(str(data["stats"])))
    actual = sha256_file(raw)
    if actual != expected:
        raise ConnectomeError(f"SHA-256 do CSV difere do manifesto auditado ({actual[:12]} != {expected[:12]}); não vou usar outro dataset.")
    full, ids, stats = build_adjacency(raw)
    matrix, core_ids, components = strong_core(full, ids)
    stats |= {"stronglyConnectedComponents": components, "coreNeurons": int(matrix.shape[0]), "corePairs": int(matrix.nnz),
              "coreSynapses": int(matrix.sum()), "coreSynapseFraction": float(matrix.sum() / full.sum())}
    cache.parent.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(cache, data=matrix.data, indices=matrix.indices, indptr=matrix.indptr, shape=np.array(matrix.shape), ids=core_ids,
                        sha256=np.array(expected), version=np.array(CACHE_VERSION), stats=np.array(json.dumps(stats)))
    return Core(matrix, core_ids, expected, stats)
