# Count OpenCode requests on localhost

Use this fixture in a disposable OpenCode profile. Its two model IDs are synthetic. The mock accepts only `demo-model`. The second ID, `probe`, is a deliberate mismatch for the small model. It makes background traffic visible without recording prompts.

From the repository root, use a persistent server for the first run.

```sh
python3 -I route_mock.py --port 8099 --expect chat | tee route-example.jsonl
```

In a separate terminal, copy only `examples/opencode/opencode.json` to a fresh directory outside this repository. Run each command from there against a fresh instance of the mock. Stop it between runs and read the log before restarting. For OpenCode 1.19.6, omit `--standalone`. These instructions were tested with the macOS arm64 clients in an isolated profile with external network access blocked.

```sh
opencode run --standalone --model localroute/demo-model --format json 'Output OK'
opencode run --standalone --model localroute/demo-model --format json --title 'Route check' 'Output OK'
```

Read the assistant response and check for `ROUTE_OK`. Count the server results from the repository root.

```sh
python3 -I examples/opencode/summarize.py < route-example.jsonl
```

The first command lets the client generate its own title. The second gives the session a title. For a control, change only `small_model` to `localroute/demo-model` and repeat the first command. The summary counts outcomes without relying on arrival order. It is specific to Chat Completions and does not tell you which request reached a real service or what a provider billed.

[Measured outcomes](observations.jsonl) use v=1 for 1.19.6 and v=2 for 2.6.4. In the records, `auto` accepts both models, `probe` rejects the small model, and `pin-probe` supplies a title with the same invalid small model. Each row is one clean run.

![Counts of local OpenCode requests for automatic and preset titles](requests.png)
