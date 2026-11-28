"""Control wirings with the same size and the same synapse-weight distribution as the real core (AGENTS.md rule 5).

  random  : the same number of directed pairs placed uniformly at random (Erdos-Renyi style); the real weights, shuffled.
  degree  : the real out-degree and in-degree of every neuron are kept; WHICH neuron connects to WHICH is shuffled
            (the targets of all pairs are permuted; each pair keeps its weight).
A dense control is not built: a dense network of 127,536 neurons would need about 16 billion weights.
These destroy the specific wiring on purpose. If a controlled network does as well as the real one, the real wiring is not
what makes the result.
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp


def _coo(matrix: sp.csr_matrix) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    coo = matrix.tocoo()
    return coo.row.astype(np.int64), coo.col.astype(np.int64), coo.data.astype(np.float32)


def _ensure_incoming(rows, cols, data, n, rng):
    """Every neuron needs at least one incoming pair (the network averages its inputs)."""
    missing = np.setdiff1d(np.arange(n), np.unique(cols))
    if len(missing):
        rows = np.concatenate([rows, rng.integers(0, n, len(missing))])
        cols = np.concatenate([cols, missing])
        data = np.concatenate([data, np.ones(len(missing), dtype=np.float32)])
    return rows, cols, data


def random_sparse(matrix: sp.csr_matrix, seed: int) -> sp.csr_matrix:
    n = matrix.shape[0]
    rng = np.random.default_rng(seed)
    _, _, data = _coo(matrix)
    rows, cols = rng.integers(0, n, len(data)), rng.integers(0, n, len(data))
    rows, cols, data = _ensure_incoming(rows, cols, rng.permutation(data), n, rng)
    return sp.coo_matrix((data, (rows, cols)), shape=(n, n)).tocsr()


def degree_matched(matrix: sp.csr_matrix, seed: int) -> sp.csr_matrix:
    n = matrix.shape[0]
    rng = np.random.default_rng(seed)
    rows, cols, data = _coo(matrix)
    rows, cols, data = _ensure_incoming(rows, rng.permutation(cols), data, n, rng)
    return sp.coo_matrix((data, (rows, cols)), shape=(n, n)).tocsr()


WIRINGS = {"flywire": lambda matrix, seed: matrix, "random": random_sparse, "degree": degree_matched}
