"""Train and evaluate the connectome-wired agent (run with the project's venv: numpy, scipy, pandas).

    venv/bin/python -m src.agents.train_brain train    --out data/processed/brain_v1.npz --meta data/metadata/brain_v1.json
    venv/bin/python -m src.agents.train_brain evaluate --model data/processed/brain_v1.npz

Only the readout is trained (ridge regression, closed form) on generated songs (training seeds), the press threshold tau is
tuned on separate validation songs, and the evaluation uses other songs again plus the two demo sequences. Hyperparameters
(gain, input gain) are chosen on validation only. The wiring is never changed. Not a scientific result by itself: the task is
easy and no control networks are built here.
"""
from __future__ import annotations

import argparse
import concurrent.futures as futures
import json
import platform
import sys
import time
from dataclasses import asdict
from pathlib import Path

import numpy as np
import scipy

from ..brain.connectome import load_core
from ..brain.controls import WIRINGS
from ..brain.reservoir import Reservoir
from .brain_agent import BrainAgent, BrainConfig, BrainModel, Replay, choose_neurons, collect, decisions_from_features, fit_readout
from .headless import aggregate, run_episode
from .sequences import generate_sequence

PRESET_CYCLE = ("easy", "medium", "hard", "motif")
TRAIN_SEED0, VAL_SEED0, TEST_SEED0 = 1000, 2000, 3000    # disjoint seed ranges: training / validation / evaluation songs


def songs(seed0: int, count: int, duration_ms: int) -> list[dict]:
    return [generate_sequence(PRESET_CYCLE[i % len(PRESET_CYCLE)], seed0 + i, durationMs=duration_ms) for i in range(count)]


_WORKER: dict = {}


def _init_worker(config_dict: dict) -> None:
    config = BrainConfig(**config_dict)
    core = load_core()
    groups, readout = choose_neurons(core.matrix.shape[0], config)
    wired = WIRINGS[config.wiring](core.matrix, config.wiring_seed)
    _WORKER.update(config=config, reservoir=Reservoir(wired, gain=config.gain, leak=config.leak, inhibition=config.inhibition), groups=groups, readout=readout)


def _collect_one(sequence: dict):
    w = _WORKER
    return collect(w["reservoir"], w["config"], w["groups"], w["readout"], sequence)


def collect_many(config: BrainConfig, sequences: list[dict], workers: int):
    with futures.ProcessPoolExecutor(max_workers=workers, initializer=_init_worker, initargs=(asdict(config),)) as pool:
        return list(pool.map(_collect_one, sequences))


def tune_tau(model: BrainModel, val_features: list[np.ndarray], val_sequences: list[dict], grid=(0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.6)) -> tuple[float, dict]:
    results = {}
    for tau in grid:
        summaries = [run_episode(Replay(decisions_from_features(model, f, tau)), seq, tick_ms=model.config.tick_ms)
                     for f, seq in zip(val_features, val_sequences)]
        results[tau] = aggregate(summaries)
    best = max(results, key=lambda t: results[t]["accuracyPercent"]["mean"])
    return best, {str(t): {"accuracyPercent": r["accuracyPercent"]["mean"], "hits": r["hits"]["mean"], "wrong": r["wrong"]["mean"],
                           "misses": r["misses"]["mean"], "outside": r["outside"]["mean"]} for t, r in results.items()}


def train(config: BrainConfig, *, train_songs: int, val_songs: int, duration_ms: int, workers: int) -> tuple[BrainModel, dict]:
    started = time.time()
    core = load_core()
    train_seq, val_seq = songs(TRAIN_SEED0, train_songs, duration_ms), songs(VAL_SEED0, val_songs, duration_ms)
    both = collect_many(config, train_seq + val_seq, workers)
    train_data, val_data = both[:train_songs], both[train_songs:]
    groups, readout = choose_neurons(core.matrix.shape[0], config)
    mean, std, weights, bias = fit_readout([f for f, _ in train_data], [y for _, y in train_data], config.ridge)
    model = BrainModel(config, groups, readout, mean, std, weights, bias, core.source_sha256)
    tau, grid = tune_tau(model, [f for f, _ in val_data], val_seq)
    model.config.tau = tau
    report = {"tau": tau, "validation": grid[str(tau)], "tauGrid": grid, "trainSongs": [s["meta"]["sha256"] for s in train_seq],
              "validationSongs": [s["meta"]["sha256"] for s in val_seq], "seconds": round(time.time() - started, 1)}
    model.notes = {"trainSongs": train_songs, "validationSongs": val_songs, "durationMs": duration_ms, "validation": report["validation"]}
    return model, report


def build_agent(model: BrainModel) -> BrainAgent:
    core = load_core()
    if core.source_sha256 != model.core_sha256:
        raise ValueError("O modelo foi treinado com outro dataset (hash diferente).")
    c = model.config
    return BrainAgent(model, Reservoir(WIRINGS[c.wiring](core.matrix, c.wiring_seed), gain=c.gain, leak=c.leak, inhibition=c.inhibition))


def evaluate(model: BrainModel, *, test_songs: int, duration_ms: int) -> dict:
    from .reactive import ReactiveAgent
    agent = build_agent(model)
    sequences = {"demo20": "demo20", "demo23": "demo23", **{f"test-{i}": s for i, s in enumerate(songs(TEST_SEED0, test_songs, duration_ms))}}
    rows = {}
    for name, sequence in sequences.items():
        brain = run_episode(agent, sequence, tick_ms=model.config.tick_ms)
        baseline = run_episode(ReactiveAgent(seed=1), sequence, tick_ms=model.config.tick_ms)
        rows[name] = {"brain": brain["performance"], "brainCompute": brain["compute"], "baseline": baseline["performance"],
                      "preset": sequence["meta"]["preset"] if isinstance(sequence, dict) else name}
    return rows


def _meta(model: BrainModel, report: dict, weights_sha: str) -> dict:
    return {"schema": "mosca-brain-model/1", "kind": "connectome-reservoir", "config": asdict(model.config), "datasetSha256": model.core_sha256,
            "weightsFileSha256": weights_sha, "report": report, "versions": {"python": platform.python_version(), "numpy": np.__version__, "scipy": scipy.__version__},
            "note": "HYPOTHESIS. Input and readout neurons are chosen at random (arbitrary). Only the readout is trained. Not the real fly; no control networks."}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("train")
    t.add_argument("--out", type=Path, default=Path("data/processed/brain_v1.npz"))
    t.add_argument("--meta", type=Path)
    t.add_argument("--seed", type=int, default=1)
    t.add_argument("--gain", type=float, default=1.0)
    t.add_argument("--leak", type=float, default=0.5)
    t.add_argument("--input-gain", type=float, default=2.0)
    t.add_argument("--readout", type=int, default=2000)
    t.add_argument("--wiring", choices=sorted(WIRINGS), default="flywire")
    t.add_argument("--wiring-seed", type=int, default=0)
    t.add_argument("--train-songs", type=int, default=8)
    t.add_argument("--val-songs", type=int, default=4)
    t.add_argument("--duration-ms", type=int, default=20000)
    t.add_argument("--workers", type=int, default=6)
    e = sub.add_parser("evaluate")
    e.add_argument("--model", type=Path, default=Path("data/processed/brain_v1.npz"))
    e.add_argument("--test-songs", type=int, default=4)
    e.add_argument("--duration-ms", type=int, default=20000)
    args = parser.parse_args()
    if args.cmd == "train":
        config = BrainConfig(seed=args.seed, gain=args.gain, leak=args.leak, input_gain=args.input_gain, readout_size=args.readout, wiring=args.wiring, wiring_seed=args.wiring_seed)
        model, report = train(config, train_songs=args.train_songs, val_songs=args.val_songs, duration_ms=args.duration_ms, workers=args.workers)
        weights_sha = model.save(args.out)
        if args.meta:
            args.meta.parent.mkdir(parents=True, exist_ok=True)
            args.meta.write_text(json.dumps(_meta(model, report, weights_sha), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
        print(json.dumps({"saved": str(args.out), "weightsSha256": weights_sha, **report}, indent=1, ensure_ascii=False))
    else:
        rows = evaluate(BrainModel.load(args.model), test_songs=args.test_songs, duration_ms=args.duration_ms)
        print(json.dumps(rows, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    sys.exit(main())
