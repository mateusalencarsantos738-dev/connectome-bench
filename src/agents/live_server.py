"""Local HTTP server that lets an external Python agent play the Mosca game shown in the browser.

Protocol (JSON over HTTP, loopback only):
  GET  /hello   -> {"schema": "mosca-agent/1", "kind", "label", "params", "observation": {lookaheadMs, pastMs}, "implementation"}
  POST /reset   body {"seed": int?}  -> {"ok": true, "label", "params"}   (start of every run)
  POST /decide  body = mosca-observation/1  -> {"schema": "mosca-actions/1", "actions": [{"channel", "atMs"}]}

The agent served today is the reactive baseline (not neural). Run:  python3 -m src.agents.live_server --port 8790
Security: binds to 127.0.0.1 by default, refuses foreign Host headers (DNS rebinding) and non-local browser
origins, limits the body size, and never writes files. Standard library only.
"""
from __future__ import annotations

import argparse
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from .observation import OBSERVATION_SCHEMA
from .reactive import ReactiveAgent

AGENT_SCHEMA = "mosca-agent/1"
ACTIONS_SCHEMA = "mosca-actions/1"
MAX_BODY_BYTES = 64 * 1024
LOCAL_NAMES = {"127.0.0.1", "localhost", "::1"}


def _is_local_origin(origin: str) -> bool:
    parts = urlsplit(origin)
    return parts.scheme in ("http", "https") and (parts.hostname or "") in LOCAL_NAMES


class LiveHandler(BaseHTTPRequestHandler):
    server_version = "MoscaLiveAgent/1"
    protocol_version = "HTTP/1.1"
    # Low latency: without these, headers and body leave in separate packets and Nagle + delayed ACK add ~40 ms
    # to every decision (measured: 41 ms median on loopback before this change).
    disable_nagle_algorithm = True
    wbufsize = 65536  # buffered wfile; flushed once per response by handle_one_request

    # --- helpers -------------------------------------------------------
    def log_message(self, fmt, *args):  # quiet by default; the server prints one line at startup
        if getattr(self.server, "verbose", False):
            super().log_message(fmt, *args)

    def _host_ok(self) -> bool:
        return (urlsplit("//" + (self.headers.get("Host") or "")).hostname or "") in LOCAL_NAMES

    def _cors(self) -> dict:
        origin = self.headers.get("Origin")
        if origin and _is_local_origin(origin):
            return {"Access-Control-Allow-Origin": origin, "Vary": "Origin"}
        return {}

    def _send(self, status: int, payload: dict | None = None, extra: dict | None = None) -> None:
        body = b"" if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in {**self._cors(), **(extra or {})}.items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _error(self, status: int, message: str) -> None:
        # The request body may be unread; on a keep-alive connection it would be parsed as the next request.
        self.close_connection = True
        self._send(status, {"error": message}, {"Connection": "close"})

    def _read_json(self):
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self._error(400, "Content-Length inválido."); return None
        if length < 0 or length > MAX_BODY_BYTES:
            self._error(413, "Corpo grande demais."); return None
        raw = self.rfile.read(length) if length else b""
        try:
            data = json.loads(raw.decode("utf-8")) if raw else {}
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._error(400, "JSON inválido."); return None
        if not isinstance(data, dict):
            self._error(400, "O corpo deve ser um objeto JSON."); return None
        return data

    def _guard(self) -> bool:
        if not self._host_ok():
            self._error(403, "Host não permitido."); return False
        origin = self.headers.get("Origin")
        if origin and not _is_local_origin(origin):
            self._error(403, "Origem não permitida."); return False
        return True

    # --- routes --------------------------------------------------------
    def do_OPTIONS(self):
        if not self._guard():
            return
        self._send(204, None, {"Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Content-Type",
                               "Access-Control-Allow-Private-Network": "true", "Access-Control-Max-Age": "600"})

    def do_GET(self):
        if not self._guard():
            return
        if urlsplit(self.path).path != "/hello":
            self._error(404, "Rota desconhecida."); return
        agent = self.server.agent
        hello = {"schema": AGENT_SCHEMA, "kind": agent.kind, "label": agent.label, "params": agent.params,
                 "observation": agent.observation_spec, "implementation": getattr(agent, "implementation", "python-stdlib")}
        if getattr(agent, "preferred_tick_ms", None):
            hello["tickMs"] = agent.preferred_tick_ms
        self._send(200, hello)

    def do_POST(self):
        if not self._guard():
            return
        path = urlsplit(self.path).path
        if path not in ("/reset", "/decide"):
            self._error(404, "Rota desconhecida."); return
        data = self._read_json()
        if data is None:
            return
        agent = self.server.agent
        with self.server.lock:
            if path == "/reset":
                try:
                    agent.reset(seed=data["seed"]) if "seed" in data else agent.reset()
                except ValueError as error:
                    self._error(400, str(error)); return
                self._send(200, {"ok": True, "label": agent.label, "params": agent.params}); return
            problem = _validate_observation(data)
            if problem:
                self._error(400, problem); return
            try:
                actions = agent.decide(data)
            except ValueError as error:
                self._error(400, str(error)); return
            telemetry = getattr(agent, "last", None)
        reply = {"schema": ACTIONS_SCHEMA, "actions": actions}
        if telemetry is not None:
            reply["telemetry"] = telemetry  # real quantities of the model (readout scores, input-group activity, mean |activity|)
        self._send(200, reply)


def _validate_observation(data: dict) -> str | None:
    if data.get("schema") != OBSERVATION_SCHEMA:
        return "Esquema de observação inválido."
    for key in ("timeMs", "tickMs", "durationMs", "lookaheadMs", "pastMs"):
        if isinstance(data.get(key), bool) or not isinstance(data.get(key), (int, float)):
            return f"Campo inválido: {key}."
    notes = data.get("upcoming")
    if not isinstance(notes, list) or len(notes) > 500:
        return "Campo inválido: upcoming."
    for note in notes:
        if (not isinstance(note, dict) or not isinstance(note.get("id"), str) or note.get("channel") not in ("E1", "E2", "E3", "E4", "E5")
                or isinstance(note.get("inMs"), bool) or not isinstance(note.get("inMs"), (int, float))):
            return "Nota inválida em upcoming."
    return None


def make_server(host: str = "127.0.0.1", port: int = 8790, agent=None, verbose: bool = False) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer((host, port), LiveHandler)
    server.agent = agent or ReactiveAgent()
    server.lock = threading.Lock()
    server.verbose = verbose
    server.daemon_threads = True
    return server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--host", default="127.0.0.1", help="padrão 127.0.0.1; não exponha na rede")
    parser.add_argument("--port", type=int, default=8790)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--agent", choices=["reactive", "brain"], default="reactive")
    parser.add_argument("--model", default="data/processed/brain_v1.npz", help="modelo treinado (só com --agent brain)")
    parser.add_argument("--verbose", action="store_true")
    args = parser.parse_args()
    if args.agent == "brain":
        # needs numpy/scipy/pandas: run with the project's venv. Not the real fly: a network wired like the FlyWire connectome.
        from .brain_agent import BrainModel
        from .train_brain import build_agent
        agent = build_agent(BrainModel.load(args.model))
        agent.implementation = "python-numpy"
        description = "rede com a fiação do cérebro da mosca (FlyWire v783) + leitor treinado; NÃO é a mosca real"
    else:
        agent, description = ReactiveAgent(seed=args.seed), "linha de base reativa, NÃO neural"
    server = make_server(args.host, args.port, agent, args.verbose)
    print(f"Agente externo ({description}) em http://{args.host}:{server.server_address[1]}  — Ctrl+C para parar", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
