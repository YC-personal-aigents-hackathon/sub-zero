# Scripted Harbor adapters (not an agent)

Copied from cliu78's fork of personal-agent-bench (branch `submission/harbor-specialists`, upstream PR #5)
so they live in our repo, as TraceRoot's maintainers suggested.

**These are deterministic scripts with no model.** They match the public tasks' exact instruction text and
HTML, so 5/5 runs only show that a script written from the public scenarios passes them. They are NOT a
score for the Subzero agent and must not be reported as one. Upstream did not merge them for that reason.

What is worth keeping from this work: with only a prompt reminder, both Codex models kept the gym
membership but never cancelled SleepAudio, so "ask the owner" needs an explicit rule in code, not a hint in a
prompt. That matches Subzero's design (policy and approval are code). The agent's own measured results are
in [../LIVE_BENCHMARK.md](../LIVE_BENCHMARK.md).

Layout mirrors the benchmark repo (`harbor_ext/adapters/...`). To run them, copy `harbor_ext/` into a
personal-agent-bench checkout and follow `docs/add-your-agent.md`. Not imported by Subzero, not run in CI.
