"""Run the synthetic routing vectors. Only --loopback opens sockets."""
import argparse
from functools import partial
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent


class NoRoute(ValueError):
    pass


def bind(catalog, policy, request, send):
    """Resolve once. The returned callable remembers only the ID, protocol and transport."""
    model = request["model"]
    row = next((m for m in catalog["data"] if m["id"] == model), None)
    if row is None:
        raise NoRoute("unknown model ID")

    order = policy["tie_break"]
    sdk = request.get("sdk", order)
    needs = set(request.get("need", [])) | {"effort:" + request.get("effort", "omit")}
    candidates = [request["explicit"]] if "explicit" in request else [row.get("recommended_api"), *order]
    for protocol in candidates:
        if protocol not in sdk or protocol not in row["api"]:
            continue
        if needs.issubset(policy["features"][model][protocol]):
            return partial(send, model, protocol)
    raise NoRoute(f"no common route for {model} with {sorted(needs)}")


def loopback(model, protocol):
    """Check the selected path and ID against the existing single-model mock."""
    import http.client
    import threading

    from route_mock import Handler, LocalServer

    paths = {"chat-completions": "/v1/chat/completions", "responses": "/v1/responses",
             "messages": "/v1/messages"}
    body = {"model": model}
    if protocol == "responses":
        body["input"] = "synthetic"
    else:
        body["messages"] = [{"role": "user", "content": "synthetic"}]
    if protocol == "messages":
        body["max_tokens"] = 16
    with LocalServer(("127.0.0.1", 0), Handler) as server:
        server.model, server.once = model, False
        server.expect = "chat" if protocol == "chat-completions" else protocol
        worker = threading.Thread(target=server.serve_forever, args=(0.02,))
        worker.start()
        conn = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
        try:
            conn.request("POST", paths[protocol], json.dumps(body), {"Content-Type": "application/json"})
            response = conn.getresponse()
            if response.status != 200 or b"ROUTE_OK" not in response.read():
                raise AssertionError(f"unexpected reply on {paths[protocol]}")
        finally:
            conn.close()
            server.shutdown()
            worker.join()


def check(use_http):
    if use_http:
        sys.path.insert(0, str(HERE.parents[1]))  # Load this checkout’s route_mock.py under -I.
    catalog = json.loads((HERE / "catalog.json").read_text())
    policy = json.loads((HERE / "vectors.json").read_text())
    calls = []

    def send(model, protocol):
        calls.append((model, protocol))
        if use_http:
            loopback(model, protocol)

    rejected = 0
    for case in policy["cases"]:
        calls.clear()
        try:
            run = bind(catalog, policy, case, send)
        except NoRoute:
            if case["want"] is not None or calls:
                raise
            rejected += 1
            continue
        if case["want"] is None:
            raise AssertionError(f"{case['name']}: expected preflight rejection")
        run()
        if calls != [(case["model"], case["want"])]:
            raise AssertionError(f"{case['name']}: got {calls}")

    calls.clear()
    refresh = policy["refresh"]
    request = {"model": refresh["model"]}
    run = bind(catalog, policy, request, send)
    run()
    row = next(m for m in catalog["data"] if m["id"] == request["model"])
    row["recommended_api"] = refresh["recommended_api"]
    run()
    bind(catalog, policy, request, send)()
    if calls != [(request["model"], p) for p in refresh["want"]]:
        raise AssertionError("route changed during a run or stale route used for a new run")
    print(f"{len(policy['cases'])} cases passed, {rejected} rejected before dispatch. Refresh check passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--loopback", action="store_true", help="send fixed text to the local route mock")
    check(parser.parse_args().loopback)
