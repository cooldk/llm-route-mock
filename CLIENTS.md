# Connect a test client

In one terminal start the mock. Keep that terminal visible to see the route and status.

```sh
python3 -I route_mock.py --port 8099
```

Use a disposable workspace without project settings, provider overrides, proxies or real keys. Keep these experiments separate from your normal client configuration. Only the mock is restricted to loopback by design. A client can still have its own plugins, background traffic and update checks. Use an isolated environment if that matters for your test.

## OpenCode 2.6.1

Create an `opencode.json` in your disposable workspace.

```json
{
  "providers": {
    "localroute": {
      "package": "@opencode/ai/providers/openai-compatible",
      "settings": { "baseURL": "http://127.0.0.1:8099/v1" },
      "models": { "quick": { "modelID": "demo-model" } }
    }
  }
}
```

```sh
opencode run --standalone --model localroute/quick --format json --title 'Route check' 'Return this test response without using any tools.'
```

[Count title requests](examples/opencode/) if one command produces more than one POST. That fixture also covers OpenCode 1.19.6 and 2.6.4.

The local key `quick` resolves to `demo-model`. Removing `modelID` while keeping the alias is a useful negative control. A list of models can contain an alias even when the server will reject it.

To exercise the other protocols, keep that alias and use the package and URL below. The OpenCode Responses adapter also requires `"apiKey": "local-test"` inside `settings`. Without it the client can stop at `provider.auth` before sending any request.

| Package | Local baseURL | Expected POST |
| --- | --- | --- |
| `@opencode/ai/providers/openai-compatible` | `http://127.0.0.1:8099/v1` | `/v1/chat/completions` |
| `@opencode/ai/providers/openai-compatible/responses` | `http://127.0.0.1:8099/v1` | `/v1/responses` |
| `@opencode/ai/providers/anthropic-compatible` | `http://127.0.0.1:8099/v1` | `/v1/messages` |

## Codex CLI 0.153.2

Create a fresh directory for the test, use it as `CODEX_HOME` in a new shell and save the following as `config.toml` inside it.

```toml
model = "demo-model"
model_provider = "localroute"
check_for_update_on_startup = false

[model_providers.localroute]
name = "Local route"
base_url = "http://127.0.0.1:8099/v1"
wire_api = "responses"
request_max_retries = 0
stream_max_retries = 0

[analytics]
enabled = false
```

Run in an empty directory, with the temporary `CODEX_HOME` still set.

```sh
codex exec --ephemeral --skip-git-repo-check --sandbox read-only --json --color never -o answer.txt 'Return this test response without using any tools.'
```

Expect `ROUTE_OK` in `answer.txt`. Dropping the version prefix from the URL gives `missing_version`. Keeping the version prefix but changing the configured model gives `model_mismatch`. Both report 404.

## JavaScript SDKs

The optional [SDK smoke test](sdk-smoke.mjs) checks plain and streamed responses with both official SDKs. It uses the `local-test` placeholder and restricts its fetches to the supplied numeric loopback origin. The OpenAI SDK takes a versioned URL. The Anthropic SDK used here adds its own version segment.

In a scratch directory containing a copy of `sdk-smoke.mjs`, install the test dependencies and run the checks. Installing packages requires network access. The Python server itself has no dependencies.

```sh
npm install --ignore-scripts --no-save openai@7.77.0 @anthropic-ai/sdk@1.22.0
node sdk-smoke.mjs http://127.0.0.1:8099/v1
```
