import http.client
import json
import threading
import unittest
from pathlib import Path

from src.agents.live_server import make_server
from src.agents.observation import build_observation
from src.agents.reactive import ReactiveAgent

GOLDEN = json.loads((Path(__file__).parent / "data" / "reactive_golden.json").read_text(encoding="utf-8"))
SEQUENCE = GOLDEN["sequences"]["demo20"]


class ServerTests(unittest.TestCase):
    def setUp(self):
        self.server = make_server("127.0.0.1", 0, ReactiveAgent(seed=1))
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.addCleanup(self._stop)

    def _stop(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)

    def call(self, method, path, body=None, headers=None, raw=None):
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        payload = raw if raw is not None else (json.dumps(body).encode() if body is not None else None)
        merged = {"Content-Type": "application/json", **(headers or {})}
        connection.request(method, path, body=payload, headers=merged)
        response = connection.getresponse()
        data = response.read()
        connection.close()
        return response.status, dict(response.getheaders()), (json.loads(data) if data else None)

    def observation(self, t):
        return build_observation(SEQUENCE, t, lookahead_ms=600, past_ms=200, tick_ms=10)

    def test_hello_describes_a_non_neural_baseline(self):
        status, _, hello = self.call("GET", "/hello")
        self.assertEqual(status, 200)
        self.assertEqual(hello["schema"], "mosca-agent/1")
        self.assertEqual(hello["kind"], "reactive-baseline")
        self.assertEqual(hello["observation"], {"lookaheadMs": 600, "pastMs": 200})
        self.assertNotIn("neural", hello["label"].lower())
        self.assertEqual(hello["params"]["seed"], 1)

    def test_a_full_run_over_http_equals_the_in_process_agent(self):
        local = ReactiveAgent(seed=1)
        self.call("POST", "/reset", {})
        for t in range(0, SEQUENCE["durationMs"] + 1, 10):
            observation = self.observation(t)
            status, _, reply = self.call("POST", "/decide", observation)
            self.assertEqual(status, 200)
            self.assertEqual(reply["schema"], "mosca-actions/1")
            self.assertEqual(reply["actions"], local.decide(observation), f"tick {t}")

    def test_reset_restarts_and_accepts_a_new_seed(self):
        t_values = [0, 10, 20, 30]
        first = [self.call("POST", "/decide", self.observation(t))[2]["actions"] for t in t_values]
        self.call("POST", "/reset", {})
        again = [self.call("POST", "/decide", self.observation(t))[2]["actions"] for t in t_values]
        self.assertEqual(first, again)
        status, _, reply = self.call("POST", "/reset", {"seed": 7})
        self.assertEqual((status, reply["params"]["seed"]), (200, 7))
        self.assertIn("semente 7", reply["label"])
        self.assertEqual(self.call("POST", "/reset", {"seed": -1})[0], 400)
        self.assertEqual(self.call("POST", "/reset", {"seed": "x"})[0], 400)

    def test_invalid_requests_are_rejected_without_changing_state(self):
        good = self.observation(0)
        for bad in ({**good, "schema": "other"}, {**good, "timeMs": "0"}, {**good, "upcoming": "no"},
                    {**good, "upcoming": [{"id": 1, "channel": "E1", "inMs": 0}]},
                    {**good, "upcoming": [{"id": "a", "channel": "E9", "inMs": 0}]},
                    {**good, "upcoming": [{"id": "a", "channel": "E1", "inMs": True}]}, {}):
            with self.subTest(bad=str(bad)[:60]):
                self.assertEqual(self.call("POST", "/decide", bad)[0], 400)
        self.assertEqual(self.call("POST", "/decide", raw=b"not json")[0], 400)
        self.assertEqual(self.call("POST", "/decide", raw=b"[1,2]")[0], 400)
        self.assertEqual(self.call("POST", "/decide", raw=b"\xff\xfe")[0], 400)
        status, headers, _ = self.call("POST", "/decide", raw=b"x" * (64 * 1024 + 1))
        self.assertEqual(status, 413)
        self.assertEqual(headers.get("Connection"), "close", "error responses close the connection (unread body)")
        self.assertEqual(self.call("GET", "/nope")[0], 404)
        self.assertEqual(self.call("POST", "/nope", {})[0], 404)
        # still the same stream as a fresh agent after all those failures
        self.call("POST", "/reset", {})
        expected = ReactiveAgent(seed=1).decide(good)
        self.assertEqual(self.call("POST", "/decide", good)[2]["actions"], expected)

    def test_only_local_origins_and_hosts_are_allowed(self):
        for origin in ("http://127.0.0.1:41855", "http://localhost:3000"):
            status, headers, _ = self.call("GET", "/hello", headers={"Origin": origin})
            self.assertEqual(status, 200)
            self.assertEqual(headers["Access-Control-Allow-Origin"], origin)
        for origin in ("http://evil.example", "https://127.0.0.1.evil.example", "null"):
            status, headers, _ = self.call("GET", "/hello", headers={"Origin": origin})
            self.assertEqual(status, 403, origin)
            self.assertNotIn("Access-Control-Allow-Origin", headers)
        self.assertEqual(self.call("GET", "/hello", headers={"Host": "evil.example"})[0], 403)
        self.assertEqual(self.call("GET", "/hello", headers={"Host": "127.0.0.1.evil.example:80"})[0], 403)

    def test_preflight_allows_json_posts_from_a_local_page_only(self):
        status, headers, _ = self.call("OPTIONS", "/decide", headers={"Origin": "http://127.0.0.1:41855",
                                       "Access-Control-Request-Method": "POST", "Access-Control-Request-Private-Network": "true"})
        self.assertEqual(status, 204)
        self.assertIn("POST", headers["Access-Control-Allow-Methods"])
        self.assertIn("Content-Type", headers["Access-Control-Allow-Headers"])
        self.assertEqual(headers["Access-Control-Allow-Private-Network"], "true")
        self.assertEqual(self.call("OPTIONS", "/decide", headers={"Origin": "http://evil.example"})[0], 403)

    def test_it_binds_to_loopback_by_default(self):
        self.assertEqual(self.server.server_address[0], "127.0.0.1")

    def test_low_latency_settings_and_a_loose_round_trip_bound(self):
        # Guards the Nagle/delayed-ACK regression (~41 ms per decision). The bound is deliberately loose so a busy
        # machine does not make the test flaky; the pre-fix median was ~41 ms, a healthy loopback is well under 10 ms.
        from src.agents.live_server import LiveHandler
        self.assertTrue(LiveHandler.disable_nagle_algorithm)
        self.assertGreater(LiveHandler.wbufsize, 0)
        connection = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        body = json.dumps(self.observation(0)).encode()
        samples = []
        import time
        for _ in range(40):
            started = time.perf_counter()
            connection.request("POST", "/decide", body=body, headers={"Content-Type": "application/json"})
            connection.getresponse().read()
            samples.append((time.perf_counter() - started) * 1000)
        connection.close()
        samples.sort()
        self.assertLess(samples[len(samples) // 2], 25, f"median {samples[len(samples) // 2]:.1f} ms")


if __name__ == "__main__":
    unittest.main()
