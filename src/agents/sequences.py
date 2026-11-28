"""Seeded generator of note sequences for the Mosca task, with difficulty presets.

The demo has a single 4 s sequence of 20 notes; almost any agent saturates it. This generator makes many
different, reproducible sequences so agents can be compared where they differ.

    from src.agents.sequences import generate_sequence
    sequence = generate_sequence("hard", seed=3)   # {"durationMs", "events", "meta"} -> run_episode(agent, sequence)

Reproducibility: every random draw comes from mulberry32 (the same 32-bit generator as the agents), never from
Python's `random`, so a (preset, seed) pair gives byte-identical sequences on any machine and Python version.
`meta.sha256` fingerprints the sequence; tests pin it so an accidental change to the generator is caught.
Draw order per note is fixed (documented in `_random_pattern` / `_motif_pattern`).

The presets are a HYPOTHESIS about useful difficulty levels (more notes per second, closer notes, repeating motifs);
they are not calibrated against any model. A sequence is a test input, not a result.
"""
from __future__ import annotations

import hashlib
import json
import math

from .reactive import mulberry32

GENERATOR = "mosca-sequence/1"
CHANNELS = ("E1", "E2", "E3", "E4", "E5")
NOTE_MS = 180            # duration of a plain note (same as the demo's noteDurationMs)
MIN_GAP_FLOOR_MS = 40    # same lower bound as the judge's smallest hit window
PATTERNS = ("random", "motif")

DEFAULTS = {"durationMs": 30000, "leadInMs": 1000, "tailMs": 600, "channels": list(CHANNELS), "gapMs": [300, 600],
            "pattern": "random", "motifLength": 6, "jitterMs": 15, "noRepeat": False, "sustainRate": 0.0, "sustainMs": [400, 1200]}

# HYPOTHESIS: difficulty levels, not calibrated against any model.
PRESETS = {
    "easy": {"channels": ["E1", "E3", "E5"], "gapMs": [600, 1000], "noRepeat": True},
    "medium": {"gapMs": [300, 600]},
    "hard": {"gapMs": [140, 300]},
    "motif": {"gapMs": [250, 500], "pattern": "motif", "motifLength": 6, "jitterMs": 15},
}


def _check(params: dict) -> None:
    def number(key, low, high, integer=True):
        value = params[key]
        ok = isinstance(value, int) and not isinstance(value, bool) if integer else isinstance(value, (int, float)) and not isinstance(value, bool)
        if not ok or not math.isfinite(value) or not low <= value <= high:
            raise ValueError(f"Parâmetro fora da faixa: {key}")
    number("durationMs", 3000, 300000); number("leadInMs", 0, 5000); number("tailMs", 200, 5000)
    number("motifLength", 2, 16); number("jitterMs", 0, 50); number("sustainRate", 0, 1, integer=False)
    for key in ("gapMs", "sustainMs"):
        pair = params[key]
        if not isinstance(pair, (list, tuple)) or len(pair) != 2 or any(isinstance(v, bool) or not isinstance(v, int) for v in pair):
            raise ValueError(f"{key} deve ser [mínimo, máximo] inteiros.")
    low, high = params["gapMs"]
    if not MIN_GAP_FLOOR_MS <= low <= high <= 5000:
        raise ValueError("gapMs fora da faixa (40 ≤ mínimo ≤ máximo ≤ 5000).")
    s_low, s_high = params["sustainMs"]
    if not 200 <= s_low <= s_high <= 3000:
        raise ValueError("sustainMs fora da faixa (200 ≤ mínimo ≤ máximo ≤ 3000).")
    channels = params["channels"]
    if not isinstance(channels, (list, tuple)) or not channels or len(set(channels)) != len(channels) or any(c not in CHANNELS for c in channels):
        raise ValueError("channels deve ser uma lista sem repetição de E1..E5.")
    if params["noRepeat"] and len(channels) < 2:
        raise ValueError("noRepeat exige pelo menos 2 canais.")
    if params["pattern"] not in PATTERNS:
        raise ValueError(f"pattern desconhecido: {params['pattern']!r}")
    if params["pattern"] == "motif" and low - params["jitterMs"] < MIN_GAP_FLOOR_MS:
        raise ValueError("jitterMs grande demais para o gapMs mínimo (o intervalo cairia abaixo de 40 ms).")
    if params["leadInMs"] + params["tailMs"] + NOTE_MS >= params["durationMs"]:
        raise ValueError("durationMs curto demais para leadInMs + tailMs.")


class _Draws:
    """Thin wrapper over mulberry32; every helper consumes exactly one draw."""
    def __init__(self, seed: int):
        self._rng = mulberry32(seed)

    def integer(self, low: int, high: int) -> int:
        return low + math.floor(self._rng() * (high - low + 1))

    def pick(self, items: list):
        return items[min(len(items) - 1, math.floor(self._rng() * len(items)))]

    def unit(self) -> float:
        return self._rng()


def _random_pattern(p: dict, draws: _Draws, last_time: int) -> list[tuple[int, str]]:
    """Per note, in this order: gap (1 draw), channel (1 draw). The first note sits exactly at leadInMs."""
    notes, time, previous = [], p["leadInMs"], None
    first = True
    while time <= last_time:
        if not first:
            time += draws.integer(*p["gapMs"])
            if time > last_time:
                break
        pool = [c for c in p["channels"] if not (p["noRepeat"] and c == previous)]
        channel = draws.pick(pool)
        notes.append((time, channel)); previous, first = channel, False
    return notes


def _motif_pattern(p: dict, draws: _Draws, last_time: int) -> list[tuple[int, str]]:
    """First the motif (per step: gap, channel = 2 draws), then repetitions (per note: 1 jitter draw)."""
    motif = [(draws.integer(*p["gapMs"]), draws.pick(p["channels"])) for _ in range(p["motifLength"])]
    notes, time, index = [], p["leadInMs"], 0
    jitter = p["jitterMs"]
    while time <= last_time:
        channel = motif[index % len(motif)][1]
        notes.append((time, channel))
        gap = motif[index % len(motif)][0] + draws.integer(-jitter, jitter)
        time += max(MIN_GAP_FLOOR_MS, gap)
        index += 1
    return notes


def generate_sequence(preset, seed: int = 1, **overrides) -> dict:
    """Return {"durationMs", "events", "meta"} for a preset name (or a params dict) and an integer seed."""
    if isinstance(seed, bool) or not isinstance(seed, int) or not 0 <= seed <= 4294967295:
        raise ValueError("Semente inválida.")
    if isinstance(preset, str):
        if preset not in PRESETS:
            raise ValueError(f"Preset desconhecido: {preset!r} (use {', '.join(PRESETS)})")
        name, base = preset, PRESETS[preset]
    elif isinstance(preset, dict):
        name, base = None, preset
    else:
        raise ValueError("preset deve ser um nome ou um dicionário de parâmetros.")
    unknown = sorted((set(base) | set(overrides)) - set(DEFAULTS))
    if unknown:
        raise ValueError(f"Parâmetro desconhecido: {', '.join(unknown)}")
    params = {**DEFAULTS, **base, **overrides}
    params["channels"], params["gapMs"], params["sustainMs"] = list(params["channels"]), list(params["gapMs"]), list(params["sustainMs"])
    _check(params)
    draws = _Draws(seed)
    last_time = params["durationMs"] - params["tailMs"] - NOTE_MS
    notes = (_motif_pattern if params["pattern"] == "motif" else _random_pattern)(params, draws, last_time)
    events = []
    for index, (time, channel) in enumerate(notes):
        event = {"eventId": f"g{index + 1}-{channel}", "channel": channel, "timestampMs": time}
        if params["sustainRate"] > 0:  # always 2 draws per note when enabled, so alignment never depends on the outcome
            hold, length = draws.unit(), draws.integer(*params["sustainMs"])
            limit = params["durationMs"] - params["tailMs"] - time
            if hold < params["sustainRate"] and min(length, limit) >= 200:
                event["sustainMs"] = min(length, limit)
        events.append(event)
    body = {"durationMs": params["durationMs"], "events": events}
    digest = hashlib.sha256(json.dumps(body, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    meta = {"generator": GENERATOR, "preset": name, "seed": seed, "params": params, "notes": len(events),
            "densityPerSec": round(len(events) / (params["durationMs"] / 1000), 4), "sha256": digest}
    return {**body, "meta": meta}
