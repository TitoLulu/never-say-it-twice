# never-say-it-twice

A Claude Code plugin that gives every project a persistent memory. It watches your sessions, extracts decisions and failure patterns, and injects the right rules back into the right place at the moment they matter — without you ever pasting anything into a file by hand.

## What it does

The plugin has two layers:

**Hooks (zero API calls, always fast):**

| Hook | What it captures |
|---|---|
| `Stop` | Raw transcript messages → `.memory/sessions.jsonl` |
| `PostToolUse` | Failed commands and their output → `.memory/failures.jsonl` |
| `PreToolUse` | Keyword-matches tool calls against high-priority rules; blocks violations |

**Claude Code itself (via injected `CLAUDE.md`) handles the intelligence:**

At the start of every session, the plugin's injected `CLAUDE.md` instructs Claude to read `.memory/`, surface relevant past decisions, and apply hard rules — without any background process or separate API call. When something is decided mid-session, Claude writes it directly to `.memory/rules.json`. When a rule goes stale, Claude removes it.

The write path is `.memory/` (sessions, failures, rules, events). The read path is Claude Code's native `CLAUDE.md` loading.

## Install

No extra dependencies. The plugin uses only Python's standard library — hooks capture data with zero external API calls.

Then install from the marketplace:

```bash
/plugin install never-say-it-twice --marketplace TitoLulu/never-say-it-twice
```

Or load directly from a local clone:

```bash
claude --plugin-dir /path/to/never-say-it-twice/solution
```

You need an `ANTHROPIC_API_KEY` in your environment. The plugin makes Claude API calls on session end and on tool failures.

## What it writes and where

All files are written inside the project directory being worked in, never in the plugin's own directory.

| Path | What it is |
|---|---|
| `.memory/events.jsonl` | Append-only log — one line per pipeline run, never modified |
| `.memory/rules.json` | Active rules index with expiry conditions and priorities |
| `CLAUDE.md` | Project-root rules (global decisions, architectural constraints) |
| `<folder>/CLAUDE.md` | Folder-scoped rules, written only when a decision belongs to that folder |

The plugin never reads or writes outside the project directory. It never stores secret values — the Reviewer agent rejects any entry that contains an API key, token, password, or env variable value.

## How it covers the six scored jobs

| Job | Mechanism |
|---|---|
| Remember what was agreed, and why | `Stop` hook reads the transcript; Observer extracts decisions with context; Builder writes them to the right `CLAUDE.md` |
| Know when a rule stops applying | Planner sets an `expiry_condition` per rule; Pruner checks it on every session end against git status and the file list |
| Apply a rule only where it belongs | Planner assigns a `scope_path`; Builder writes each rule to `<scope_path>/CLAUDE.md`, not the root |
| Learn from what went wrong | `PostToolUse` hook fires on failures; the full pipeline captures the root cause immediately |
| Keep the instructions clean | Builder replaces superseded rules rather than appending; Reviewer rejects duplicates; Pruner removes expired rules |
| Stop a rule being broken again | Rules with `priority: high` are checked by Reviewer's block mode on every `PreToolUse`; Claude Code cancels the action and shows the reason |

## Network calls

None. The plugin makes zero network calls. Hooks write only to local files in `.memory/`. Claude Code's own session handles all AI reasoning via the injected `CLAUDE.md`.
