---
name: project-memory
description: Load project memory from past sessions — decisions, rules, and failure patterns captured in .memory/
---

# Never Say It Twice — Project Memory

This plugin captures session history in `.memory/` as you work. Use it.

## At the start of every session

If `.memory/` exists in this project, do the following before anything else:

1. **Read `.memory/rules.json`** — these are hard rules agreed in past sessions. Apply them without being asked. If a rule has `"priority": "high"`, never violate it. If a rule has an `expiry_condition` that is now met (e.g. a branch was merged), remove it from the file.

2. **Scan `.memory/sessions.jsonl`** (last 2 entries) — extract any decisions, agreements, or constraints that are relevant to what the user is working on now. Surface them briefly: "From last session: you agreed X" or "Reminder: Y is off-limits until Z."

3. **Scan `.memory/failures.jsonl`** (last 5 entries) — note any recurring failure patterns so you don't repeat them.

## During the session

**When a decision is made or something is agreed:** write it immediately to `.memory/rules.json` by appending an entry:
```json
{"id": "nst_<4-char-random>", "timestamp": "<ISO>", "content": "<clear instruction>", "scope_path": ".", "priority": "medium", "expiry_condition": "never", "block_keywords": []}
```
- `scope_path`: use `"."` for project-wide, or a folder path like `"src/api"` for scoped rules
- `priority`: `"high"` = block future violations; `"medium"` = remind; `"low"` = background
- `expiry_condition`: `"never"` or a condition like `"branch redesign is merged"`
- `block_keywords`: for `"high"` priority rules, list 2–4 keywords that identify violations

**When something fails and you understand why:** append to `.memory/failures.jsonl`:
```json
{"timestamp": "<ISO>", "tool": "<tool>", "input": {}, "output": "<error snippet>", "root_cause": "<one sentence>"}
```

**When an instruction goes stale** (the code moved, the task is done, the branch merged): remove it from `rules.json` rather than leaving a contradiction.

## Keeping instructions clean

- Replace a rule that is superseded. Never append a contradiction.
- Remove rules whose `expiry_condition` has been met.
- Keep `rules.json` short — scan it whenever you write a new rule and remove anything redundant.
- Never write a secret (API key, token, password, env value) into any `.memory/` file.
