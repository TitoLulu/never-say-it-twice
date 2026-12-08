# never-say-it-twice

A Claude Code plugin that gives every project a persistent memory. It watches your sessions, extracts decisions and failure patterns, and injects the right rules back into the right place at the moment they matter — without you ever pasting anything into a file by hand.

## What it does

Each session, five agents work together in a pipeline:

| Agent | Job |
|---|---|
| **Observer** | Watches hook events (session end, tool failures) and extracts memory-worthy signals |
| **Planner** | Turns signals into typed memory entries with scope, expiry condition, and priority |
| **Reviewer** | Rejects secrets, duplicates, and contradictions; blocks tool calls that violate high-priority rules |
| **Builder** | Merges approved entries into scoped `CLAUDE.md` files, replacing outdated rules rather than appending |
| **Pruner** | Retires rules whose expiry condition has been met or whose referenced file no longer exists |

The write path is an append-only event log (`.memory/events.jsonl`) and a rules index (`.memory/rules.json`). The read path is Claude Code's native `CLAUDE.md` loading — rules land in the folder they belong to, so Claude sees them only when working in that context.

## Install

```bash
pip install anthropic
```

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

The plugin calls the Anthropic API (api.anthropic.com) on three events:

1. **Session end** (`Stop` hook) — full five-agent pipeline
2. **Tool failure** (`PostToolUse` hook, Bash only) — full pipeline
3. **Before every tool call** (`PreToolUse` hook) — single Reviewer call, only when high-priority rules exist; uses a fast model (Haiku) to keep latency low

No other network calls are made. No data leaves the machine except to the Anthropic API.
