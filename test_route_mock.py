import http.client
import json
import subprocess
import sys
import unittest
from pathlib import Path
from urllib.parse import urlsplit

SCRIPT = Path(__file__).with_name("route_mock.py")
CHAT = "/v1/chat/completions"
MODEL = "demo-model"
PAYLOAD = {"model": MODEL, "messages": [{"role": "user", "content": "synthetic"}]}


class RouteMockTest(unittest.TestCase):
    def launch(self, *args):
        child = subprocess.Popen([sys.executable, "-I", SCRIPT, *args], stdin=subprocess.DEVNULL,
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(self.stop, child)
        base = urlsplit(json.loads(child.stdout.readline())["base_url"])
        self.assertEqual((base.hostname, base.path), ("127.0.0.1", "/v1"))
        self.port, self.child = base.port, child

    def stop(self, child):
        if child.poll() is None:
            child.terminate()
        try:
            _, errors = child.communicate(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.communicate()
            self.fail("Mock did not stop")
        self.assertEqual(errors, "")

    def request(self, path, *, method="POST", data=PAYLOAD, headers=None):
        body = None if method == "GET" else data if isinstance(data, bytes) else json.dumps(data).encode()
        client = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        try:
            client.request(method, path, body, headers or {})
            resp = client.getresponse()
            raw = resp.read().decode()
            report = json.loads(self.child.stdout.readline())
            self.assertEqual(resp.status, report["status"])
            if resp.getheader("Content-Type") == "text/event-stream":
                frames = [line[6:] for line in raw.splitlines() if line.startswith("data: ")]
                return report, [json.loads(x) if x != "[DONE]" else x for x in frames]
            return report, json.loads(raw)
        finally:
            client.close()

    def test_catalog_and_custom_model(self):
        self.launch("--model", "example/pro-1")
        report, body = self.request("/v1/models", method="GET")
        self.assertEqual(report["result"], "catalog")
        self.assertEqual([m["id"] for m in body["data"]], ["example/pro-1"])
        self.assertEqual(self.request(CHAT, data={"model": "example/pro-1"})[0]["status"], 200)
        self.assertEqual(self.request(CHAT)[0]["result"], "model_mismatch")

    def test_same_status_different_fix(self):
        self.launch()
        for path, problem in [
            ("/responses", "missing_version"),
            ("/v1/v1/messages", "double_version"),
            ("/v1/responses/responses", "full_endpoint"),
            (CHAT + "/chat/completions", "full_endpoint"),
            ("/v1/other", "unknown_route"),
        ]:
            with self.subTest(path=path):
                report, body = self.request(path)
                self.assertEqual((report["status"], report["result"]), (404, problem))
                self.assertIn("hint", report)
                self.assertEqual(body["error"]["code"], problem)
        report, _ = self.request("/v1/responses", data={"model": "unknown"})
        self.assertEqual((report["status"], report["result"]), (404, "model_mismatch"))

    def test_non_streaming(self):
        self.launch()
        for route, key, message, nested in [
            (CHAT, "choices", "message", "content"),
            ("/v1/responses", "output", "content", "text"),
            ("/v1/messages", "content", "text", None),
        ]:
            with self.subTest(route=route):
                report, body = self.request(route)
                self.assertEqual((report["status"], report["stream"]), (200, False))
                value = body[key][0][message]
                if isinstance(value, list):
                    value = value[0]
                self.assertEqual(value[nested] if nested else value, "ROUTE_OK")

    def test_chat_usage_after_finish_reason(self):
        self.launch()
        for requested in [True, False]:
            data = dict(PAYLOAD, stream=True, stream_options={"include_usage": requested})
            _, events = self.request(CHAT, data=data)
            self.assertEqual(events[-1], "[DONE]")
            self.assertEqual(events[1]["choices"][0]["delta"]["content"], "ROUTE_OK")
            self.assertEqual(events[2]["choices"][0]["finish_reason"], "stop")
            if requested:
                self.assertEqual(events[-2]["usage"]["total_tokens"], 10)
                self.assertEqual(events[-2]["choices"], [])
            else:
                self.assertEqual(len(events), 4)

    def test_responses_events(self):
        self.launch()
        _, events = self.request("/v1/responses", data={"model": MODEL, "stream": True, "input": "test"})
        self.assertEqual([e["sequence_number"] for e in events], list(range(len(events))))
        self.assertEqual(events[-1]["type"], "response.completed")
        usage = events[-1]["response"]["usage"]
        self.assertEqual(usage["input_tokens_details"], {"cached_tokens": 0, "cache_write_tokens": 0})
        self.assertEqual(usage["output_tokens_details"]["reasoning_tokens"], 0)
        self.assertEqual(events[-1]["response"]["output"][0]["content"][0]["text"], "ROUTE_OK")

    def test_messages_events(self):
        self.launch()
        _, events = self.request("/v1/messages", data=dict(PAYLOAD, stream=True), headers={"x-api-key": "local-test"})
        self.assertEqual(events[0]["message"]["usage"]["input_tokens"], 7)
        self.assertEqual(events[2]["delta"]["text"], "ROUTE_OK")
        self.assertEqual(events[-2]["usage"]["output_tokens"], 3)
        self.assertEqual(events[-1]["type"], "message_stop")

    def test_report_does_not_echo_private_fields(self):
        self.launch()
        marker = "synthetic-marker-123"
        cases = [
            (CHAT + "?query=" + marker, dict(PAYLOAD, messages=[{"content": marker}]), {}),
            ("/" + marker, PAYLOAD, {}),
            (CHAT, {"model": marker}, {}),
            (CHAT, PAYLOAD, {"Authorization": "Bearer " + marker}),
            (CHAT, PAYLOAD, {"x-api-key": marker}),
        ]
        for route, data, headers in cases:
            report, response = self.request(route, data=data, headers=headers)
            self.assertNotIn(marker, json.dumps([report, response]))
            if headers:
                self.assertEqual(report["status"], 401)

    def test_protocol_expectation(self):
        self.launch("--expect", "messages")
        self.assertEqual(self.request(CHAT)[0]["result"], "protocol")
        self.assertEqual(self.request("/v1/messages")[0]["status"], 200)

    def test_body_and_local_guards(self):
        self.launch()
        for headers, status in [({"Host": "example.org"}, 403), ({"Origin": "https://example.org"}, 403),
                                ({"Content-Encoding": "br"}, 415), ({"Content-Length": "9000000"}, 413)]:
            self.assertEqual(self.request(CHAT, headers=headers)[0]["status"], status)
        for bad in [b"{", b"\xff", [], {}, dict(PAYLOAD, stream="false")]:
            self.assertEqual(self.request(CHAT, data=bad)[0]["status"], 400)
        self.assertEqual(self.request("/v1/models")[0]["status"], 405)
        self.assertEqual(self.request(CHAT, method="GET")[0]["status"], 405)

    def test_once_ignores_discovery_and_reports_exit_code(self):
        for path, expected in [(CHAT, 0), ("/chat/completions", 1)]:
            self.launch("--once")
            self.request("/v1/models", method="GET")
            self.request(path, headers={"Authorization": "Bearer local-test"})
            self.assertEqual(self.child.wait(timeout=5), expected)


if __name__ == "__main__":
    unittest.main()
