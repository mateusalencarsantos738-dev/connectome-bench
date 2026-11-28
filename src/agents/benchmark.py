"""Run an agent over generated sequences (presets x sequence seeds x agent seeds) in the headless engine.

    python3 -m src.agents.benchmark reactive --presets easy,medium,hard,motif --sequence-seeds 1-5 --agent-seeds 1-5

Reference agents (both are the non-neural reactive baseline with different parameters):
  reactive  the default baseline (reaction delay, timing error, 8% wrong channel, 5% skipped notes)
  ceiling   no noise at all: presses every visible note at its exact time (the best a window-limited agent can do)
  floor     always presses a wrong channel (the worst case)
The ceiling and the floor anchor the scale: a model is only informative where it lands strictly between them and
different from the baseline. Task metrics are pooled over sequence seeds x agent seeds; compute is NOT mixed in.
Not neural activity and not a scientific result by itself.
"""
from __future__ import annotations

import argparse
import json
from typing import Callable, Iterable

from .headless import _parse_seeds, aggregate, run_episode
from .reactive import ReactiveAgent
from .sequences import PRESETS, generate_sequence

REFERENCE_AGENTS: dict[str, Callable[[int], ReactiveAgent]] = {
    "reactive": lambda seed: ReactiveAgent(seed=seed),
    "ceiling": lambda seed: ReactiveAgent(seed=seed, skipRate=0, wrongRate=0, timingJitterMs=0, reactionJitterMs=0, reactionMs=50),
    "floor": lambda seed: ReactiveAgent(seed=seed, skipRate=0, wrongRate=1),
}


def run_suite(make_agent: Callable[[int], object], presets: Iterable[str] = ("easy", "medium", "hard", "motif"),
              sequence_seeds: Iterable[int] = range(1, 6), agent_seeds: Iterable[int] = range(1, 6), **options) -> dict:
    """Returns {"rows": [...one per episode...], "aggregate": {preset: aggregate(...)}, "sequences": {id: meta}}."""
    presets, sequence_seeds, agent_seeds = list(presets), list(sequence_seeds), list(agent_seeds)
    rows, sequences, grouped = [], {}, {}
    for preset in presets:
        for sequence_seed in sequence_seeds:
            sequence = generate_sequence(preset, sequence_seed)
            sequence_id = f"{preset}-s{sequence_seed}"
            sequences[sequence_id] = {k: sequence["meta"][k] for k in ("preset", "seed", "notes", "densityPerSec", "sha256")}
            for agent_seed in agent_seeds:
                summary = run_episode(make_agent(agent_seed), sequence, **options)
                grouped.setdefault(preset, []).append(summary)
                rows.append({"sequence": sequence_id, "agentSeed": agent_seed, "performance": summary["performance"],
                             "meanDecisionMs": summary["compute"]["meanDecisionMs"] if summary.get("compute") else None})
    return {"rows": rows, "sequences": sequences, "aggregate": {preset: aggregate(items) for preset, items in grouped.items()}}


def main() -> None:
    parser = argparse.ArgumentParser(description="Benchmark headless sobre sequências geradas.")
    parser.add_argument("agent", choices=sorted(REFERENCE_AGENTS))
    parser.add_argument("--presets", default="easy,medium,hard,motif")
    parser.add_argument("--sequence-seeds", default="1-5")
    parser.add_argument("--agent-seeds", default="1-5")
    parser.add_argument("--tick-ms", type=int, default=10)
    args = parser.parse_args()
    presets = [p for p in args.presets.split(",") if p]
    unknown = [p for p in presets if p not in PRESETS]
    if unknown:
        parser.error(f"preset desconhecido: {', '.join(unknown)}")
    result = run_suite(REFERENCE_AGENTS[args.agent], presets, _parse_seeds(args.sequence_seeds), _parse_seeds(args.agent_seeds), tick_ms=args.tick_ms)
    print(json.dumps({"config": {"agent": args.agent, "presets": presets, "sequenceSeeds": _parse_seeds(args.sequence_seeds),
                                 "agentSeeds": _parse_seeds(args.agent_seeds), "tickMs": args.tick_ms},
                      "sequences": result["sequences"], "aggregate": result["aggregate"]}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
