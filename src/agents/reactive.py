"""Reactive baseline agent: a Python port of ActionSource.createReactive (ui/action-source.js).

It is a computational baseline, NOT a model of the fly and NOT connectome-based. It only uses the
observation (notes inside its lookahead window), notices a note after a reaction delay, aims with
timing jitter, and sometimes presses the wrong channel or skips the note. Draws come from a seeded
PRNG (mulberry32), exactly 6 per note, so the same seed gives the same decisions. A golden test
(tests/test_agents_reactive.py) checks it against the JavaScript agent.
"""
from __future__ import annotations

import math

KIND = "reactive-baseline"
CHANNELS = ("E1", "E2", "E3", "E4", "E5")
DEFAULTS = {"seed": 1, "lookaheadMs": 600, "reactionMs": 130, "reactionJitterMs": 30, "timingJitterMs": 45,
            "wrongRate": 0.08, "skipRate": 0.05, "minReactionMs": 50}
RANGES = {"lookaheadMs": (100, 3000), "reactionMs": (50, 1000), "reactionJitterMs": (0, 300), "timingJitterMs": (0, 300),
          "wrongRate": (0, 1), "skipRate": (0, 1), "minReactionMs": (10, 500)}
_MASK = 0xFFFFFFFF


def _imul(a: int, b: int) -> int:
    return (a * b) & _MASK


def mulberry32(seed: int):
    """Same 32-bit generator as the JavaScript side (unsigned arithmetic modulo 2**32)."""
    state = seed & _MASK

    def rng() -> float:
        nonlocal state
        state = (state + 0x6D2B79F5) & _MASK
        t = state
        t = _imul(t ^ (t >> 15), t | 1)
        t = (t ^ ((t + _imul(t ^ (t >> 7), t | 61)) & _MASK)) & _MASK
        return ((t ^ (t >> 14)) & _MASK) / 4294967296

    return rng


def _js_round(value: float) -> int:
    return math.floor(value + 0.5)  # Math.round rounds halves up; Python's round() does not


class ReactiveAgent:
    kind = KIND

    def __init__(self, **options):
        unknown = sorted(set(options) - set(DEFAULTS))
        if unknown:
            raise ValueError(f"Parâmetro desconhecido: {', '.join(unknown)}")
        params = {**DEFAULTS, **options}
        seed = params["seed"]
        if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 4294967295:
            raise ValueError("Semente inválida.")
        for key, (low, high) in RANGES.items():
            value = params[key]
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError(f"Parâmetro fora da faixa: {key}")
        if params["wrongRate"] + params["skipRate"] > 1:
            raise ValueError("wrongRate + skipRate não pode passar de 1.")
        self.params = params
        self.label = f"agente reativo (linha de base, Python) · semente {seed}"
        self.observation_spec = {"lookaheadMs": params["lookaheadMs"], "pastMs": 200}
        self.reset()

    def reset(self, seed: int | None = None) -> None:
        if seed is not None:
            if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 4294967295:
                raise ValueError("Semente inválida.")
            self.params = {**self.params, "seed": seed}
            self.label = f"agente reativo (linha de base, Python) · semente {seed}"
        self._rng = mulberry32(self.params["seed"])
        self._seen: set[str] = set()

    def _gauss(self) -> float:
        # Bounded Gaussian (Box-Muller, clipped at 2 sigma), same as the JavaScript side.
        value = math.sqrt(-2 * math.log(1 - self._rng())) * math.cos(2 * math.pi * self._rng())
        return max(-2.0, min(2.0, value))

    def decide(self, observation: dict) -> list[dict]:
        p, rng, out = self.params, self._rng, []
        for note in observation["upcoming"]:
            if note["id"] in self._seen:
                continue
            self._seen.add(note["id"])
            draw = rng()
            # Every note consumes exactly 6 random draws, so skipping one never shifts the others' randomness.
            if draw < p["skipRate"]:
                rng(); self._gauss(); self._gauss()
                continue
            channel = note["channel"]
            if draw < p["skipRate"] + p["wrongRate"]:
                others = [c for c in CHANNELS if c != note["channel"]]
                channel = others[min(len(others) - 1, math.floor(rng() * len(others)))]
            else:
                rng()
            now = observation["timeMs"]
            noticed = now + max(p["minReactionMs"], p["reactionMs"] + p["reactionJitterMs"] * self._gauss())
            aimed = now + note["inMs"] + p["timingJitterMs"] * self._gauss()
            at_ms = min(observation["durationMs"], max(0, _js_round(max(aimed, noticed))))
            out.append({"channel": channel, "atMs": at_ms})
        return out
