"""Observation builder, a port of AgentContract.buildObservation (ui/agent-contract.js).

An agent only sees the notes inside a window around "now"; never the full score.
"""
from __future__ import annotations

OBSERVATION_SCHEMA = "mosca-observation/1"


def build_observation(sequence: dict, time_ms: float, *, lookahead_ms: float, past_ms: float, tick_ms: int) -> dict:
    """Notes appear when they are `lookahead_ms` away and stay for `past_ms` after their time."""
    upcoming = []
    for event in sequence["events"]:
        in_ms = event["timestampMs"] - time_ms
        if -past_ms <= in_ms <= lookahead_ms:
            sustain = event.get("sustainMs", 0)
            upcoming.append({"id": event["eventId"], "channel": event["channel"], "inMs": in_ms,
                             "holdMs": sustain if sustain > 0 else 0})
    return {"schema": OBSERVATION_SCHEMA, "timeMs": time_ms, "tickMs": tick_ms, "durationMs": sequence["durationMs"],
            "lookaheadMs": lookahead_ms, "pastMs": past_ms, "upcoming": upcoming}
