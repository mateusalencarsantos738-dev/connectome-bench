"""A recurrent "brain" whose wiring is a given sparse connectivity matrix (HYPOTHESIS, not a model of the fly).

Each neuron has an activity x_i. At every step it averages the activity of the neurons that connect to it, weighted by
their synapse counts, minus a global inhibition (the mean activity), then squashes it:

    x <- (1 - leak) * x + leak * tanh( gain * ( M x - inhibition * mean(x) ) + input )        M = incoming weights, normalised per neuron

What is borrowed from the fly is only WHO connects to whom and how strongly. Everything else is a choice made here and
is documented as such: all connections are treated as excitatory (neurotransmitter types are predictions, not ground
truth, and are not used), there are no spikes, no delays and no time constants taken from biology. The result is a
recurrent network used as a "reservoir": its dynamics are fixed, only a final readout is trained (see brain_agent).
"""
from __future__ import annotations

import numpy as np
import scipy.sparse as sp


def normalise_incoming(matrix: sp.csr_matrix) -> sp.csr_matrix:
    """M[post, pre] = synapses(pre -> post) / total synapses into post. Every row must have incoming synapses."""
    incoming = matrix.T.tocsr().astype(np.float32)
    totals = np.asarray(incoming.sum(axis=1)).ravel()
    if (totals <= 0).any():
        raise ValueError("Há neurônios sem entrada; use o núcleo fortemente conectado.")
    return (sp.diags((1.0 / totals).astype(np.float32)) @ incoming).tocsr()


class Reservoir:
    def __init__(self, matrix: sp.csr_matrix, *, gain: float = 1.2, leak: float = 0.5, inhibition: float = 1.0):
        if not (matrix.shape[0] == matrix.shape[1] and matrix.shape[0] > 1):
            raise ValueError("A matriz deve ser quadrada.")
        if not (0 < leak <= 1) or gain <= 0 or inhibition < 0:
            raise ValueError("Parâmetros inválidos (0 < leak <= 1, gain > 0, inhibition >= 0).")
        self.size = matrix.shape[0]
        self.gain, self.leak, self.inhibition = float(gain), float(leak), float(inhibition)
        self._m = normalise_incoming(matrix)
        self.state = np.zeros(self.size, dtype=np.float32)

    def reset(self) -> None:
        self.state[:] = 0.0

    def step(self, input_index: np.ndarray | None = None, input_value: np.ndarray | None = None) -> np.ndarray:
        """One update. `input_index` must hold distinct neurons. Returns the new state (a view; copy it if you keep it)."""
        drive = self._m @ self.state
        drive -= self.inhibition * self.state.mean()
        drive *= self.gain
        if input_index is not None and len(input_index):
            drive[input_index] += input_value
        np.tanh(drive, out=drive)
        self.state *= (1.0 - self.leak)
        drive *= self.leak
        self.state += drive
        return self.state
