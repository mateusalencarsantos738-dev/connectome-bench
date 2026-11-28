"""Agent whose "brain" is a recurrent network with the FlyWire v783 wiring, plus a trained readout (HYPOTHESIS).

Honest summary, in plain words:
  1. Every note that is about to be played "lights up" a few neurons (a group per channel and per time-to-hit bin).
     WHICH neurons is an arbitrary choice made here (seeded random), NOT biology.
  2. The signal runs through the real wiring (who connects to whom, weighted by synapse counts) for a few steps.
  3. We read the activity of other, arbitrarily chosen neurons.
  4. A small readout learns to translate that activity into "press key E3 now". ONLY THE READOUT LEARNS. The wiring is
     fixed. Nothing here says the real fly would do this, and the task is easy, so a network with random wiring would
     probably do about as well; claiming anything about the connectome needs the control networks (not built yet).

kind = "connectome-reservoir". It never claims to be the fly. Not neural activity and not a scientific result by itself.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass, field
from pathlib import Path

import numpy as np

from ..brain.reservoir import Reservoir
from .observation import build_observation

KIND = "connectome-reservoir"
CHANNELS = ("E1", "E2", "E3", "E4", "E5")
CENTERS = np.arange(-90, 601, 30, dtype=np.float32)   # time-to-hit bins (ms): 24 bins from -90 to +600
SIGMA_MS = 20.0                                         # width of the bump that encodes a note's time-to-hit
MODEL_VERSION = 1


@dataclass
class BrainConfig:
    seed: int = 1                # chooses the input groups and the readout neurons (arbitrary, documented)
    group_size: int = 6          # input neurons per (channel, bin)
    readout_size: int = 2000     # neurons read out
    gain: float = 1.0
    leak: float = 0.5
    inhibition: float = 1.0
    input_gain: float = 2.0
    label_window_ms: float = 30.0
    refractory_ms: float = 80.0
    tau: float = 0.5             # a key is pressed when its score exceeds this
    ridge: float = 1.0
    tick_ms: int = 10
    wiring: str = "flywire"      # flywire (the real wiring) | random | degree (controls, see src/brain/controls.py)
    wiring_seed: int = 0
    extra: dict = field(default_factory=dict)


def encode(observation: dict, centers: np.ndarray = CENTERS, sigma: float = SIGMA_MS) -> np.ndarray:
    """[5, bins]: for each channel, a smooth bump at every visible note's time-to-hit."""
    u = np.zeros((len(CHANNELS), len(centers)), dtype=np.float32)
    for note in observation["upcoming"]:
        u[int(note["channel"][1]) - 1] += np.exp(-0.5 * ((note["inMs"] - centers) / sigma) ** 2)
    return np.minimum(u, 1.0)


MAX_CATCH_UP = 50  # at most 500 ms of missed steps are replayed


def shifted(observation: dict, back_ms: float) -> dict:
    """The observation as it was `back_ms` earlier: notes were that much further away (those not yet visible then drop out)."""
    upcoming = [{**n, "inMs": n["inMs"] + back_ms} for n in observation["upcoming"] if n["inMs"] + back_ms <= observation["lookaheadMs"]]
    return {**observation, "timeMs": observation["timeMs"] - back_ms, "upcoming": upcoming}


def labels(observation: dict, window_ms: float) -> np.ndarray:
    """Teacher signal (training only): 1 for a channel whose note is within +-window_ms of its time."""
    y = np.zeros(len(CHANNELS), dtype=np.float32)
    for note in observation["upcoming"]:
        if abs(note["inMs"]) <= window_ms:
            y[int(note["channel"][1]) - 1] = 1.0
    return y


def choose_neurons(size: int, config: BrainConfig) -> tuple[np.ndarray, np.ndarray]:
    """Arbitrary (seeded) input groups [5*bins, group_size] and readout neurons, disjoint from each other."""
    needed = len(CHANNELS) * len(CENTERS) * config.group_size
    if needed + config.readout_size > size:
        raise ValueError("A rede é pequena demais para tantos neurônios de entrada e leitura.")
    order = np.random.default_rng(config.seed).permutation(size)
    groups = order[:needed].reshape(len(CHANNELS) * len(CENTERS), config.group_size)
    return groups.astype(np.int64), np.sort(order[needed:needed + config.readout_size]).astype(np.int64)


@dataclass
class BrainModel:
    config: BrainConfig
    input_groups: np.ndarray
    readout_index: np.ndarray
    mean: np.ndarray
    std: np.ndarray
    weights: np.ndarray       # [readout_size, 5]
    bias: np.ndarray          # [5]
    core_sha256: str
    notes: dict = field(default_factory=dict)

    def save(self, path: Path) -> str:
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(path, version=np.array(MODEL_VERSION), config=np.array(json.dumps(asdict(self.config))), input_groups=self.input_groups,
                            readout_index=self.readout_index, mean=self.mean, std=self.std, weights=self.weights, bias=self.bias,
                            core_sha256=np.array(self.core_sha256), notes=np.array(json.dumps(self.notes)))
        return hashlib.sha256(path.read_bytes()).hexdigest()

    @staticmethod
    def load(path: Path) -> "BrainModel":
        with np.load(path, allow_pickle=False) as data:
            if int(data["version"]) != MODEL_VERSION:
                raise ValueError("Versão de modelo desconhecida.")
            return BrainModel(BrainConfig(**json.loads(str(data["config"]))), data["input_groups"], data["readout_index"], data["mean"], data["std"],
                              data["weights"], data["bias"], str(data["core_sha256"]), json.loads(str(data["notes"])))


class BrainAgent:
    """Implements the agent contract: kind, label, params, observation_spec, reset(), decide(observation)."""
    kind = KIND

    def __init__(self, model: BrainModel, reservoir: Reservoir):
        self.model, self.reservoir = model, reservoir
        c = model.config
        self.params = {k: v for k, v in asdict(c).items() if k != "extra"} | {"neurons": int(reservoir.size), "readoutNeurons": int(len(model.readout_index)),
                                                                           "inputNeurons": int(model.input_groups.size), "trainedReadoutOnly": True}
        neurons = f"{reservoir.size:,}".replace(",", ".")   # 127536 -> 127.536 (Brazilian thousands separator)
        self.label = f"rede com a fiação do cérebro da mosca (FlyWire v783, {neurons} neurônios) + leitor treinado · semente {c.seed}"
        self.observation_spec = {"lookaheadMs": 600, "pastMs": 200}
        self.preferred_tick_ms = c.tick_ms   # the network's time step: the live page asks for observations at this rhythm
        self._input_index = model.input_groups.reshape(-1)
        self.reset()

    def reset(self, seed: int | None = None) -> None:
        if seed is not None and seed != self.model.config.seed:
            raise ValueError("A semente deste agente é fixa no modelo treinado.")
        self.reservoir.reset()
        self._last_press, self._last_time = -1e9, None
        self.last = {"scores": [0.0] * 5, "activity": [0.0] * 5, "meanAbs": 0.0, "pressed": None}

    def features(self, observation: dict) -> np.ndarray:
        c = self.model.config
        u = encode(observation)
        values = np.repeat(u.reshape(-1), c.group_size) * np.float32(c.input_gain)
        state = self.reservoir.step(self._input_index, values)
        return state[self.model.readout_index]

    def _catch_up(self, observation: dict) -> None:
        """If ticks were skipped (a slow live link), run the network over the missed steps with the notes' earlier positions."""
        c = self.model.config
        missing = min(MAX_CATCH_UP, int(round((observation["timeMs"] - self._last_time) / c.tick_ms)) - 1)
        for k in range(missing, 0, -1):
            self.features(shifted(observation, k * c.tick_ms))

    def scores(self, features: np.ndarray) -> np.ndarray:
        z = (features - self.model.mean) / self.model.std
        return z @ self.model.weights + self.model.bias

    def decide(self, observation: dict) -> list[dict]:
        c = self.model.config
        now = observation["timeMs"]
        if self._last_time is not None:
            if now < self._last_time:
                raise ValueError("O tempo da observação voltou; reinicie o agente (reset) antes de começar outra partida.")
            if now == self._last_time:
                return []  # a repeated observation never advances the network
            self._catch_up(observation)
        self._last_time = now
        scores = self.scores(self.features(observation))
        best = int(np.argmax(scores))
        pressed = None
        if scores[best] > c.tau and now - self._last_press >= c.refractory_ms:
            pressed, self._last_press = CHANNELS[best], now
        state = self.reservoir.state
        per_channel = state[self._input_index].reshape(len(CHANNELS), -1).mean(axis=1)  # mean activity of each channel's input neurons
        self.last = {"scores": [float(s) for s in scores], "activity": [float(a) for a in per_channel], "meanAbs": float(np.abs(state).mean()), "pressed": pressed}
        return [{"channel": pressed, "atMs": now}] if pressed else []


# --------------------------- training ---------------------------------------------------------------------------------
def collect(reservoir: Reservoir, model_like: BrainModel | BrainConfig, groups: np.ndarray, readout: np.ndarray, sequence: dict,
            *, with_labels: bool = True) -> tuple[np.ndarray, np.ndarray]:
    """Run the fixed network over one sequence, one observation per tick; returns features [T, R] and teacher labels [T, 5]."""
    c = model_like.config if isinstance(model_like, BrainModel) else model_like
    spec = {"lookaheadMs": 600, "pastMs": 200}
    index = groups.reshape(-1)
    reservoir.reset()
    feats, ys = [], []
    for t in range(0, sequence["durationMs"] + 1, c.tick_ms):
        observation = build_observation(sequence, t, lookahead_ms=spec["lookaheadMs"], past_ms=spec["pastMs"], tick_ms=c.tick_ms)
        values = np.repeat(encode(observation).reshape(-1), c.group_size) * np.float32(c.input_gain)
        feats.append(reservoir.step(index, values)[readout].copy())
        ys.append(labels(observation, c.label_window_ms))
    return np.asarray(feats, dtype=np.float32), np.asarray(ys, dtype=np.float32)


def fit_readout(features: list[np.ndarray], targets: list[np.ndarray], ridge: float) -> tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]:
    """Ridge regression on standardised features (closed form). Returns mean, std, weights, bias."""
    stacked = np.concatenate(features).astype(np.float64)
    y = np.concatenate(targets).astype(np.float64)
    mean = stacked.mean(axis=0)
    std = stacked.std(axis=0) + 1e-6
    z = (stacked - mean) / std
    n = len(z)
    y_mean = y.mean(axis=0)
    gram = z.T @ z / n + ridge * np.eye(z.shape[1])
    weights = np.linalg.solve(gram, z.T @ (y - y_mean) / n)
    return mean.astype(np.float32), std.astype(np.float32), weights.astype(np.float32), y_mean.astype(np.float32)


class Replay:
    """Plays back decisions computed offline from recorded features (used to tune tau without re-running the network)."""
    kind, label, params, observation_spec = KIND, "replay", None, None

    def __init__(self, actions_by_tick: dict[int, list[dict]]):
        self._actions = actions_by_tick

    def reset(self):
        pass

    def decide(self, observation):
        return self._actions.get(int(observation["timeMs"]), [])


def decisions_from_features(model: BrainModel, features: np.ndarray, tau: float, tick_ms: int | None = None) -> dict[int, list[dict]]:
    """Apply the press rule (threshold + refractory) to recorded features of one sequence."""
    c = model.config
    tick = tick_ms or c.tick_ms
    z = (features - model.mean) / model.std
    scores = z @ model.weights + model.bias
    last, out = -1e9, {}
    for i, row in enumerate(scores):
        best = int(np.argmax(row))
        now = i * tick
        if row[best] > tau and now - last >= c.refractory_ms:
            out[now] = [{"channel": CHANNELS[best], "atMs": now}]
            last = now
    return out
