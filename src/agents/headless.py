"""Deterministic (lockstep) evaluation of an agent on the Mosca task, without a browser.

The game rules live in JavaScript (ui/*.js). This module starts the headless Node engine
(ui/headless/engine.cjs), which reuses the same MusicTimeline / PlayerSession / AgentContract as the page,
and plays the agent through it. The simulated clock WAITS for the agent at every tick, so the result depends
only on the sequence and on the agent's decisions, never on how fast the machine is. A slow agent plays
exactly like a fast one; its cost shows up only in the separately measured `compute` field.

    python3 -m src.agents.headless reactive --sequence demo20 --seeds 1-20

Not neural activity and not a scientific result by itself; it is the measuring instrument.

Limits: `timeout_s` kills the engine and is checked at every decision, so it stops a hung engine and an agent that is
too slow overall; one single `decide()` that never returns cannot be interrupted from outside (it runs in the caller's
thread). Memory is not measured. Requires Node.js.
"""
from __future__ import annotations

import argparse
import json
import math
import shutil
import statistics
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from typing import Callable, Iterable

ENGINE = Path(__file__).resolve().parents[2] / "ui" / "headless" / "engine.cjs"
METRICS = ("score", "hits", "wrong", "outside", "misses", "accuracyPercent", "bestCombo")


class HeadlessError(RuntimeError):
    """The engine or the agent broke the protocol, failed, or timed out."""


def compute_stats(samples_ms: list[float]) -> dict:
    """Same fields as the browser's mosca-compute/1. Wall time around agent.decide() only (no IPC, no engine)."""
    count = len(samples_ms)
    ordered = sorted(samples_ms)
    p95 = ordered[min(count - 1, max(0, math.ceil(0.95 * count) - 1))] if count else None
    total = sum(samples_ms)
    return {"schema": "mosca-compute/1", "clock": "time.perf_counter", "decisions": count,
            "meanDecisionMs": total / count if count else None, "p95DecisionMs": p95,
            "maxDecisionMs": ordered[-1] if count else None, "totalDecisionMs": total,
            "scope": "Somente agent.decide() em Python, medido pelo harness headless; sem IPC e sem o motor do jogo. "
                     "Tempo de parede; depende de hardware e carga.",
            "memory": None, "memoryNote": "Memória não medida.", "transport": "headless-lockstep"}


def run_episode(agent, sequence="demo20", *, tick_ms: int = 10, tolerance_ms: int = 150, node: str = "node",
                timeout_s: float = 120.0) -> dict:
    """Play one episode and return the mosca-run-summary/1 produced by the engine (with `compute` filled in).

    `agent` needs: kind, label, params, reset(), decide(observation) -> [{"channel", "atMs"}], and optionally
    observation_spec ({"lookaheadMs", "pastMs"}). `sequence` is "demo20", "demo23" or {"durationMs", "events"}.
    """
    node_path = shutil.which(node)
    if not node_path:
        raise HeadlessError(f"Node.js não encontrado ({node!r}); ele é necessário para o motor do jogo.")
    if not ENGINE.is_file():
        raise HeadlessError(f"Motor headless ausente: {ENGINE}")
    start = {"type": "start", "sequence": sequence, "tickMs": tick_ms, "toleranceMs": tolerance_ms,
             "agent": {"kind": agent.kind, "label": agent.label, "params": getattr(agent, "params", None),
                       "observation": getattr(agent, "observation_spec", None), "implementation": "python"}}
    stderr = tempfile.TemporaryFile()
    process = subprocess.Popen([node_path, str(ENGINE)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=stderr,
                               text=True, encoding="utf-8", bufsize=1)
    timed_out = threading.Event()
    watchdog = threading.Timer(timeout_s, lambda: (timed_out.set(), process.kill()))
    watchdog.daemon = True
    watchdog.start()

    def fail(message: str):
        stderr.seek(0)
        detail = stderr.read().decode("utf-8", "replace").strip()[-500:]
        raise HeadlessError(message + (f" | stderr: {detail}" if detail else ""))

    def send(message: dict) -> None:
        try:
            process.stdin.write(json.dumps(message) + "\n")
            process.stdin.flush()
        except (BrokenPipeError, ValueError):
            fail(f"Tempo esgotado ({timeout_s:g} s)." if timed_out.is_set() else "O motor headless encerrou inesperadamente.")

    def receive() -> dict:
        line = process.stdout.readline()
        if not line:
            fail(f"Tempo esgotado ({timeout_s:g} s)." if timed_out.is_set() else "O motor headless encerrou inesperadamente.")
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            fail("Resposta do motor não é JSON.")
        if message.get("type") == "error":
            fail(f"Erro do motor: {message.get('message')}")
        return message

    samples: list[float] = []
    try:
        agent.reset()
        send(start)
        if receive().get("type") != "ready":
            fail("Protocolo inesperado (esperava ready).")
        while True:
            message = receive()
            if message["type"] == "observation":
                started = time.perf_counter()
                actions = agent.decide(message["observation"])
                samples.append((time.perf_counter() - started) * 1000)
                send({"type": "actions", "actions": actions})
            elif message["type"] == "finished":
                break
            else:
                fail(f"Protocolo inesperado: {message.get('type')}")
        send({"type": "summary_request", "compute": compute_stats(samples)})
        message = receive()
        if message.get("type") != "summary":
            fail("Protocolo inesperado (esperava summary).")
        return message["summary"]
    finally:
        watchdog.cancel()
        try:
            process.stdin.close()
        except Exception:
            pass
        if process.poll() is None:
            try:
                process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        process.stdout.close()
        stderr.close()


def run_batch(make_agent: Callable[[int], object], seeds: Iterable[int], sequence="demo20", **options) -> list[dict]:
    """One episode per seed; `make_agent(seed)` builds a fresh agent."""
    return [run_episode(make_agent(seed), sequence, **options) for seed in seeds]


def aggregate(summaries: list[dict]) -> dict:
    """Mean / sample standard deviation / min / max of the task metrics (compute is NOT mixed in)."""
    if not summaries:
        raise ValueError("Sem resumos para agregar.")
    notes = [s["task"]["notesPlanned"] for s in summaries]  # sequences may differ in length when episodes are pooled
    out: dict = {"n": len(summaries), "controller": summaries[0]["controller"]["kind"],
                 "notesPlanned": {"mean": statistics.fmean(notes), "min": min(notes), "max": max(notes)}}
    for name in METRICS:
        values = [s["performance"][name] for s in summaries]
        out[name] = {"mean": statistics.fmean(values), "stdev": statistics.stdev(values) if len(values) > 1 else 0.0,
                     "min": min(values), "max": max(values)}
    return out


def _parse_seeds(text: str) -> list[int]:
    seeds: list[int] = []
    for part in text.split(","):
        low, _, high = part.partition("-")
        seeds.extend(range(int(low), int(high or low) + 1))
    return seeds


def main() -> None:
    from .reactive import ReactiveAgent
    parser = argparse.ArgumentParser(description="Avaliação headless determinística (linha de base reativa).")
    parser.add_argument("agent", choices=["reactive"])
    parser.add_argument("--sequence", default="demo20", choices=["demo20", "demo23"])
    parser.add_argument("--seeds", default="1-20", help="ex.: 1-20 ou 1,5,9")
    parser.add_argument("--tick-ms", type=int, default=10)
    args = parser.parse_args()
    seeds = _parse_seeds(args.seeds)
    summaries = run_batch(lambda seed: ReactiveAgent(seed=seed), seeds, args.sequence, tick_ms=args.tick_ms)
    print(json.dumps({"config": {"agent": "reactive-baseline", "sequence": args.sequence, "seeds": seeds, "tickMs": args.tick_ms},
                      "aggregate": aggregate(summaries)}, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
