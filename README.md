# LLM Route Mock

Find out which HTTP route your model client actually calls. Run one Python file locally, point a test client at it and compare the final path with the protocol you expected.

A missing version prefix and a wrong model ID can both give you a 404. This mock gives them different names and suggests what to change. A successful request returns the fixed text `ROUTE_OK`, as JSON or a stream.

Python 3.11+ · standard library · no account, model download or provider key

## Try it

In one terminal, start the server:

```sh
python3 -I route_mock.py --port 8099
```

In another terminal, use a synthetic prompt:

```sh
curl --noproxy 127.0.0.1 -sS http://127.0.0.1:8099/v1/responses \
  -H 'Content-Type: application/json' \
  -d '{"model":"demo-model","input":"hello"}'
```

Change the URL to `http://127.0.0.1:8099/responses`, then try the original URL with `"model":"wrong"`. Compare the three lines in the server terminal:

```jsonl
{"path": "/v1/responses", "status": 200, "result": "responses", "stream": false, "model_match": true}
{"path": "/responses", "status": 404, "result": "missing_version", "hint": "The client requested /responses. Use a base URL ending in /v1."}
{"path": "/v1/responses", "status": 404, "result": "model_mismatch", "hint": "The route matches. Check the model ID or provider prefix against --model."}
```

Stop the server with Ctrl+C. If the port is busy, leave off `--port` to get a free one. The first JSON line includes the actual `base_url`.

## Test your own client

Start with a temporary configuration and a synthetic prompt. No credentials are needed. If your SDK requires a key, set it to the literal placeholder `local-test`. The mock accepts either Bearer or x-api-key authentication with that value. Other values in those headers are rejected.

See [client recipes](CLIENTS.md) for OpenCode, Codex CLI and the JavaScript SDKs.

| Diagnostic | What to try |
| --- | --- |
| `missing_version` | Check if the base URL needs to end in `/v1`. |
| `double_version` | The client may append its own version. Remove the duplicate. |
| `full_endpoint` | Use a base URL instead of a complete inference endpoint. |
| `model_mismatch` | Compare the ID a provider expects with the alias in the client. |
| `protocol` | Check the client adapter, for example Chat Completions versus Responses. |
| `credential` | Start with a clean configuration. Supply only the test placeholder. |

To compare an explicit choice with automatic selection before sending a request, try the [offline protocol examples](examples/protocols/).

### Check a script in CI

```sh
python3 -I route_mock.py --port 8099 --expect chat --model example/small --once
```

Run your client in another process. The server exits with code 0 after a successful POST and 1 after a rejected POST. An earlier model-list GET leaves it running. Use a timeout in CI and disable automatic retries and background requests for a one-shot test.

| Endpoint | Behavior |
| --- | --- |
| GET `/v1/models` | Lists the configured synthetic ID. The default is `demo-model`. |
| POST `/v1/chat/completions` | With `stream_options.include_usage` enabled, the final usage chunk follows the stop reason. |
| POST `/v1/responses` | The text delta and completed response agree. |
| POST `/v1/messages` | A single text block, then the final message usage. |

The inference endpoints accept `"stream": true` for SSE. Synthetic usage is 7 input and 3 output tokens. Use `--expect chat`, `--expect responses` or `--expect messages` to fail when a client selects a different protocol. The default accepts all three.

## Scope and privacy

- The server binds to IPv4 loopback only and never forwards requests. Use it on a trusted machine. Other local processes can reach a loopback port.
- It reads request bodies into memory. Never send secrets or private prompts. The server prints its configured model name at startup and logs only recognized paths, status and diagnostic fields. Unknown paths are masked. Your client may have separate logs.
- This is a routing fixture. It checks the model ID, protocol and stream flag. It does not validate every provider field, emulate reasoning or tools, measure cost or prove that an upstream account can use a model.
- Use a JSON object with Content-Length, up to 4 MiB. Compressed and chunked request bodies and browser origins are unsupported. SSE events are deterministic and do not simulate network timing.

Run the local test suite with `python3 -I test_route_mock.py -v`. [MIT license](LICENSE).

Maintained by [Kunavo](https://kunavo.com/?utm_source=github&utm_medium=referral&utm_campaign=llm_route_mock_0045). Built and tested with Codex.
