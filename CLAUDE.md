@AGENTS.md

# Claude Code rules for this repo

- Read `AGENTS.md` (shared context, ownership, settled decisions) and the last 30 lines of `memory.md` before starting.
- Work only on tasks owned by the person you are acting for (see the table in `AGENTS.md`). Ask before editing another owner's files.
- After finishing a task or changing an interface, append an entry to `memory.md` (format at the top of that file) and tick the task in `specs/001-cancel-subscription-agent/tasks.md`, in the same commit as the code.
- If a settled decision in `AGENTS.md` changes, update `AGENTS.md` in the same commit.
- Policy checks, verification and ledger status changes are code, never model output. Never put credentials in prompts, traces, logs or commits.
- Spec Kit flow lives in `.claude/skills/speckit-*`; the active feature is `specs/001-cancel-subscription-agent`.
