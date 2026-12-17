#!/usr/bin/env python3
"""Diagnose the final URL, model and protocol an LLM client actually sends to loopback."""
import argparse
import json
import re
import signal
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOST = "127.0.0.1"
TEXT = "ROUTE_OK"
MAX_BYTES = 4 * 1024 * 1024
ROUTES = {"/v1/chat/completions": "chat", "/v1/responses": "responses", "/v1/messages": "messages"}
MODELS = "/v1/models"
USAGE = dict(prompt_tokens=7, completion_tokens=3, total_tokens=10)
TOKENS = dict(input_tokens=7, output_tokens=3, total_tokens=10,
              input_tokens_details=dict(cached_tokens=0, cache_write_tokens=0),
              output_tokens_details=dict(reasoning_tokens=0))


def chat(model, streaming, include_usage):
    base = dict(id="chatcmpl_local", model=model, created=int(time.time()))
    if not streaming:
        choice = dict(index=0, message=dict(role="assistant", content=TEXT), finish_reason="stop")
        return dict(**base, object="chat.completion", choices=[choice], usage=USAGE)
    base["object"] = "chat.completion.chunk"
    result = []
    for delta, stop in [({"role": "assistant"}, None), ({"content": TEXT}, None), ({}, "stop")]:
        chunk = dict(**base, choices=[dict(index=0, delta=delta, finish_reason=stop)])
        result.append((None, chunk))
    if include_usage:
        result.append((None, dict(**base, choices=[], usage=USAGE)))
    return result + [(None, "[DONE]")]


def responses(model, streaming):
    item = dict(id="msg_local", type="message", role="assistant", status="completed",
                content=[dict(type="output_text", text=TEXT, annotations=[])])
    base = dict(id="resp_local", object="response", created_at=int(time.time()), model=model,
                error=None, incomplete_details=None, tools=[], tool_choice="auto",
                parallel_tool_calls=False, instructions=None, metadata={})
    done = dict(**base, status="completed", output=[item], usage=TOKENS)
    if not streaming:
        return done
    part = dict(item_id=item["id"], output_index=0, content_index=0)
    events = [
        ("response.created", dict(response=dict(**base, status="in_progress", output=[]))),
        ("response.output_item.added", dict(output_index=0, item={**item, "content": [], "status": "in_progress"})),
        ("response.content_part.added", dict(**part, part=dict(type="output_text", text="", annotations=[]))),
        ("response.output_text.delta", dict(**part, delta=TEXT, logprobs=[])),
        ("response.output_text.done", dict(**part, text=TEXT, logprobs=[])),
        ("response.content_part.done", dict(**part, part=item["content"][0])),
        ("response.output_item.done", dict(output_index=0, item=item)),
        ("response.completed", dict(response=done)),
    ]
    return [(key, dict(type=key, sequence_number=i, **data)) for i, (key, data) in enumerate(events)]


def messages(model, streaming):
    block = dict(type="text", text=TEXT)
    base = dict(id="msg_local", type="message", role="assistant", model=model, stop_sequence=None)
    if not streaming:
        return dict(**base, content=[block], stop_reason="end_turn", usage=dict(input_tokens=7, output_tokens=3))
    start = dict(**base, content=[], stop_reason=None, usage=dict(input_tokens=7, output_tokens=0))
    events = [
        dict(type="message_start", message=start),
        dict(type="content_block_start", index=0, content_block=dict(type="text", text="")),
        dict(type="content_block_delta", index=0, delta=dict(type="text_delta", text=TEXT)),
        dict(type="content_block_stop", index=0),
        dict(type="message_delta", delta=dict(stop_reason="end_turn", stop_sequence=None),
             usage=dict(output_tokens=3)),
        dict(type="message_stop"),
    ]
    return [(event["type"], event) for event in events]


def encode_sse(events):
    chunks = []
    for event, data in events:
        if event:
            chunks.append(f"event: {event}\n")
        value = data if isinstance(data, str) else json.dumps(data)
        chunks.append(f"data: {value}\n\n")
    return "".join(chunks).encode()


def diagnose(path):
    """Only recognized protocol literals may appear in diagnostics."""
    if path in ROUTES or path == MODELS:
        return path, None
    for good in (*ROUTES, MODELS):
        suffix = good[3:]
        if path == suffix:
            return suffix, ("missing_version", f"The client requested {suffix}. Use a base URL ending in /v1.")
        if path == "/v1" + good:
            return path, ("double_version", "The client added /v1 itself. Remove one /v1 from the base URL.")
        for endpoint in ROUTES:
            if path in (endpoint + suffix, endpoint + good):
                return path, ("full_endpoint", "The client appended a route to a full endpoint. Use the API base URL.")
    return "unrecognized", ("unknown_route", "Expected /v1/chat/completions, /v1/responses or /v1/messages.")


class Handler(BaseHTTPRequestHandler):
    server_version = "RouteMock"
    sys_version = ""

    def setup(self):
        super().setup()
        self.connection.settimeout(8)

    def log_message(self, *args):
        pass

    def send_error(self, code, message=None, explain=None):
        # The default HTML error can include arbitrary parts of the request.
        self.reply(code, "http_error", "Unsupported or malformed HTTP request.")

    def reply(self, code, reason, hint=None, payload=None, streaming=False):
        report = dict(path=getattr(self, "safe_path", "unrecognized"), status=code, result=reason)
        if hint:
            report["hint"] = hint
            error_type = {401: "authentication_error", 404: "not_found_error"}.get(code, "invalid_request_error")
            payload = dict(type="error", error=dict(type=error_type, message=hint, code=reason))
        if code == 200 and getattr(self, "command", None) == "POST":
            report.update(stream=streaming, model_match=True)
        print(json.dumps(report), flush=True)
        data = encode_sse(payload) if streaming else json.dumps(payload).encode()
        try:
            self.send_response(code)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Content-Type", "text/event-stream" if streaming else "application/json")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(data)
        finally:
            self.close_connection = True
            if self.server.once and getattr(self, "command", None) == "POST":
                self.server.exit_code = int(code != 200)
                self.server.shutdown()

    def validate(self):
        self.safe_path, problem = diagnose(self.path.partition("?")[0])
        hosts = self.headers.get_all("Host", [])
        if ("Origin" in self.headers or len(hosts) != 1 or
                hosts[0] not in {f"{HOST}:{self.server.server_port}", f"localhost:{self.server.server_port}"}):
            self.reply(403, "local_only", "Use a local CLI client on 127.0.0.1.")
        elif any(v != "Bearer local-test" for v in self.headers.get_all("Authorization", [])) or any(
                v != "local-test" for v in self.headers.get_all("x-api-key", [])):
            self.reply(401, "credential", "Remove real credentials. Use the placeholder local-test.")
        elif problem:
            self.reply(404, *problem)
        else:
            return True
        return False

    def do_GET(self):
        if not self.validate():
            return
        if self.safe_path != MODELS:
            return self.reply(405, "method", "Use POST for inference.")
        entry = dict(id=self.server.model, object="model", created=1, owned_by="local")
        self.reply(200, "catalog", payload=dict(object="list", data=[entry]))

    def do_POST(self):
        if not self.validate():
            return
        if self.safe_path == MODELS:
            return self.reply(405, "method", "Use GET for the model list.")
        protocol = ROUTES[self.safe_path]
        if self.server.expect not in {"any", protocol}:
            return self.reply(400, "protocol", f"Expected {self.server.expect}, received {protocol}.")
        sizes = self.headers.get_all("Content-Length", [])
        if self.headers.get("Transfer-Encoding") or len(sizes) != 1 or not re.fullmatch(r"[0-9]{1,12}", sizes[0]):
            return self.reply(411, "length", "Send a JSON body with a single Content-Length.")
        size = int(sizes[0])
        if size > MAX_BYTES:
            return self.reply(413, "size", "Use a small synthetic prompt, at most 4 MiB of JSON.")
        if self.headers.get("Content-Encoding", "identity") != "identity":
            return self.reply(415, "encoding", "Disable request compression for the test.")
        try:
            raw = self.rfile.read(size)
            if len(raw) != size:
                raise ValueError()
            data = json.loads(raw.decode("utf-8"))
        except (ValueError, RecursionError):
            return self.reply(400, "json", "Expected a JSON object.")
        if not isinstance(data, dict) or not isinstance(data.get("model"), str):
            return self.reply(400, "model_required", "Send a string model ID.")
        if data["model"] != self.server.model:
            return self.reply(404, "model_mismatch", "The route matches. Check the model ID or provider prefix against --model.")
        stream = data.get("stream", False)
        if type(stream) is not bool:
            return self.reply(400, "stream", "The stream field must be a boolean.")
        if protocol == "chat":
            options = data.get("stream_options")
            include_usage = isinstance(options, dict) and options.get("include_usage") is True
            result = chat(self.server.model, stream, include_usage)
        elif protocol == "responses":
            result = responses(self.server.model, stream)
        else:
            result = messages(self.server.model, stream)
        self.reply(200, protocol, payload=result, streaming=stream)


class LocalServer(ThreadingHTTPServer):
    def handle_error(self, request, client_address):
        # Suppress tracebacks containing request data, including disconnected clients.
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):
            print('{"result":"request_failed"}', file=sys.stderr, flush=True)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", type=int, default=0, help="loopback port (default: choose a free port)")
    cli.add_argument("--model", default="demo-model", help="expected synthetic model ID")
    cli.add_argument("--expect", choices=("any", *ROUTES.values()), default="any", help="required inference protocol")
    cli.add_argument("--once", action="store_true", help="exit after one POST, with status 1 if it was rejected")
    args = cli.parse_args()
    if not 0 <= args.port <= 65535 or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,191}", args.model):
        cli.error("Choose port 0–65535 and a simple nonsecret model ID.")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    try:
        with LocalServer((HOST, args.port), Handler) as server:
            server.model, server.once, server.expect = args.model, args.once, args.expect
            server.exit_code = 0
            print(json.dumps(dict(base_url=f"http://{HOST}:{server.server_port}/v1",
                                  model=args.model, expect=args.expect)), flush=True)
            server.serve_forever(poll_interval=0.1)
            return server.exit_code
    except KeyboardInterrupt:
        return 0
    except OSError:
        cli.error("Cannot listen on that loopback port. Try --port 0.")


if __name__ == "__main__":
    sys.exit(main())
