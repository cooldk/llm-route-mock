# Choose a protocol before the first request

Can your client keep an explicit selection, skip an incompatible recommendation and reject a request before it reaches the network? These cases use three synthetic models. The default check runs entirely in memory with Python 3.11+.

```sh
python3 -I examples/protocols/check.py
```

## Reuse the two JSON files

1. Give [catalog.json](catalog.json) to a fake discovery transport as the body of `GET /v1/models`. Keep the full model ID, including every slash. This is a minimal subset of the OpenCode Go catalog shape. The keys in `api` indicate available protocols. Empty objects carry no endpoints or credentials.
2. Load [vectors.json](vectors.json) in your test harness. `features` supplies synthetic capabilities per model and route, separately from discovery. Apply each case to a fresh run. Capture dispatches instead of connecting to a provider.
3. Compare the selected protocol with `want`. A null value requires rejection and zero dispatches. For `refresh`, dispatch once, replace the recommendation, dispatch again on the same run and once on a new run. Compare all three choices.

The choice rules belong to this example. An explicit protocol must satisfy every requirement. Otherwise, try a compatible recommendation first, then use `tie_break` in order, regardless of the order of keys in `api`. Change that list and your expected results to test a different policy.

`sdk` limits the client’s supported protocols and defaults to all three. Every label in `need` must be available on a single route. Missing `effort` requires the `effort:omit` label. SDK default, disabled and exact levels use separate labels. These are test inputs, without claims about live model capabilities or SDK defaults.

## Check the HTTP paths too

```sh
python3 -I examples/protocols/check.py --loopback
```

This optional check sends fixed text to the repository’s single-model mock on temporary IPv4 loopback ports. It exercises the ID and path only. This standalone example does not implement or test the Orchest SDK. Reasoning, tools and continuations are outside the HTTP check. The mock’s own `GET /v1/models` stays unchanged.

| Catalog key | Mock flag | POST path |
| --- | --- | --- |
| `chat-completions` | `--expect chat` | `/v1/chat/completions` |
| `responses` | `--expect responses` | `/v1/responses` |
| `messages` | `--expect messages` | `/v1/messages` |
