# Cancellation evaluations

Run from the repository root in a fresh process. These commands need no credentials, browser, paid model calls or running service.

```sh
uv run --frozen python -m eval.run_eval --version v1
uv run --frozen python -m eval.run_eval --version v2
```

Each invocation uses the TraceRoot SDK with `local=True` and records the supplied `candidate_version`. The version labels the run. It cannot alter a verdict. The default driver exercises the team's LangGraph graph, policy, approval interrupt, resume and renewal check with scripted model and browser interactions. It does not evaluate the quality of a trained model, a live site, a reviewer or the official benchmark. With identical inputs, expect identical v1 and v2 scores.

## Cases

The runner selects exactly one source. It reads one JSON file per variant under `mocksites/variants/{seen,heldout}/` if present, otherwise the team's `mocksites.variants.SITES` registry. A registry baseline site counts as seen. An empty split reports n/a. Use `--source team` to require these inputs.

A JSON manifest looks like this. The directory fixes its split.

```json
{"id":"popup","patterns":["retention_popup"],"has_online_route":true,"offer_price":30}
```

If neither team source is available, the runner uses eight offline fixtures. Use `--source fixtures` to choose these explicitly. The three reserved combinations vary price and route. They are local controls. The scripted driver recognizes `retention_popup` and `call_wall_with_chat` and marks unsupported patterns as failures. It declines requests to spend, approves final cancellation and requires a receipt plus verified renewal off.

## Review a baseline

`python -m eval.reviewer` selects the latest completed v1 run by the modification time of its seen-failures file. To pin the input explicitly and inspect output before using it, use this command.

```sh
uv run --frozen python -m eval.reviewer eval/results/v1/RUN_ID/seen-failures.json --lessons /tmp/reviewed-lessons.md
```

The default destination is `agent/lessons.md`. Only failed seen cases are eligible. The reviewer passes known pattern and event codes, failure reasons and step counts to `MODEL_REVIEWER`. It rejects mixed splits, raw browser data, repeated JSON keys, site identifiers and selectors. Unsupported drivers, execution errors and empty inputs produce no model call. An actionable run requires `MODEL_REVIEWER` and `OPENAI_API_KEY` in the environment. Never commit environment values.

The existing graph reads the lesson file on every proposal. It still checks policy and renewal evidence in code. The offline integration test changes a temporary lesson file between requests on the same compiled graph. It verifies prompt loading only. Demonstrating an improvement requires a candidate whose behavior uses the lesson.

## Scoring and review

- Every registered variant runs once in an isolated graph. Steps count graph policy decisions. The denominator includes failures and safe stops. A safe stop earns zero passes.
- Every run gets its own `eval/results/<version>/<id>/` directory. Inspect `results.json` for per-case events and split statistics and `traceroot.json` for the reloadable SDK run. The runner prints the directory. Use `--output PATH` to change the root.
- Only `seen-failures.json` is a reviewer input. It excludes held-out cases and safe stops. Runtime output is ignored by Git. Review files before sharing.
- Execution errors are failures. They leave the step count unknown and suppress that split's average. The CLI exits nonzero after saving the evidence.
- For a real browser or model run, inject `evaluate(version, cases, source=source, execute=driver)` from `eval.run_eval`. The driver takes `(variant, version)` and returns `outcome`, `steps`, and a boolean `verified` from a code-owned check. The runner accepts only enumerated event and reason labels. Compare matching suite hashes and execution modes. Use the same inputs and change the candidate itself before claiming a gain.

Official public and held-out tasks are a separate T058 experiment.
