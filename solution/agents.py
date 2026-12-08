#!/usr/bin/env python3
"""
Never Say It Twice — multi-agent project memory system for Claude Code.

Agents:
  ObserverAgent  — extracts memory-worthy signals from hook events
  PlannerAgent   — decides type, scope, expiry condition, and priority
  ReviewerAgent  — rejects secrets, duplicates, and contradictions; blocks rule violations
  BuilderAgent   — writes approved entries into scoped CLAUDE.md files
  PrunerAgent    — retires stale and expired rules

Hook entry points (called from plugin.json):
  python3 agents.py stop           — end of session: distil memories from transcript
  python3 agents.py post_tool_use  — after a tool call: capture failure patterns
  python3 agents.py pre_tool_use   — before a tool call: block rule violations
"""

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import anthropic

# ── Models ────────────────────────────────────────────────────────────────────
FAST_MODEL = "claude-haiku-4-5-20251001"   # used on every hook call
SMART_MODEL = "claude-sonnet-4-6"          # used for planning, building, reviewing

# ── Memory paths (project root at runtime) ────────────────────────────────────
MEMORY_DIR = Path(".memory")
EVENTS_FILE = MEMORY_DIR / "events.jsonl"
RULES_FILE = MEMORY_DIR / "rules.json"


# ── Shared helpers ────────────────────────────────────────────────────────────

def _client() -> anthropic.Anthropic:
    return anthropic.Anthropic()


def _extract_json(text: str) -> dict:
    """Pull the first JSON object from a text response (handles markdown fences)."""
    # Strip ```json ... ``` fences if present
    text = re.sub(r"```(?:json)?\s*", "", text)
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        return {}
    try:
        return json.loads(match.group())
    except json.JSONDecodeError:
        return {}


def ensure_memory() -> None:
    MEMORY_DIR.mkdir(exist_ok=True)
    if not EVENTS_FILE.exists():
        EVENTS_FILE.touch()
    if not RULES_FILE.exists():
        RULES_FILE.write_text("[]")


def load_rules() -> list:
    ensure_memory()
    text = RULES_FILE.read_text().strip()
    try:
        return json.loads(text) if text else []
    except json.JSONDecodeError:
        return []


def save_rules(rules: list) -> None:
    RULES_FILE.write_text(json.dumps(rules, indent=2))


def append_event(event: dict) -> None:
    ensure_memory()
    with EVENTS_FILE.open("a") as f:
        f.write(json.dumps(event) + "\n")


def read_claude_md(path: Path) -> str:
    return path.read_text() if path.exists() else ""


def write_claude_md(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content)


def read_transcript(transcript_path: str, last_n: int = 40) -> list:
    """Return the last N messages from a Claude Code transcript JSONL."""
    path = Path(transcript_path)
    if not path.exists():
        return []
    messages = []
    for line in path.read_text().strip().splitlines()[-last_n:]:
        try:
            messages.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return messages


def git_status() -> str:
    result = subprocess.run(["git", "status", "--short"], capture_output=True, text=True)
    return result.stdout if result.returncode == 0 else ""


def project_files(limit: int = 100) -> list:
    return [
        str(p) for p in Path(".").rglob("*")
        if p.is_file() and not any(part.startswith(".") for part in p.parts)
    ][:limit]


# ── ObserverAgent ─────────────────────────────────────────────────────────────

class ObserverAgent:
    """
    Watches hook events and extracts memory-worthy signals.
    Uses a fast model — called on every hook event.
    """

    SYSTEM = """\
You are the Observer in a project memory system for Claude Code.
Extract memory-worthy signals from a Claude Code hook event.

A signal is memory-worthy when it records:
- A decision made in passing (what was decided and why)
- An agreement between human and AI ("leave X alone", "always do Y this way")
- A failure and its root cause ("this broke because …")
- A rule or constraint established for the project
- A file, folder, or branch that should be treated specially

Output ONLY valid JSON — no prose, no markdown:
{
  "signals": [
    {
      "type": "decision | rule | failure | agreement",
      "content": "clear one-sentence description of the signal",
      "context": "brief surrounding context (one sentence)",
      "scope_hint": "global | folder | file",
      "path_hint": "relative path or null"
    }
  ]
}

Output {"signals": []} when nothing is memory-worthy.
NEVER include secret values, API keys, tokens, passwords, or env variable values in any field."""

    def run(self, hook_type: str, payload: dict) -> list:
        try:
            resp = _client().messages.create(
                model=FAST_MODEL,
                max_tokens=1024,
                system=self.SYSTEM,
                messages=[{
                    "role": "user",
                    "content": f"Hook type: {hook_type}\n\nPayload:\n{json.dumps(payload, indent=2)}"
                }],
            )
            return _extract_json(resp.content[0].text).get("signals", [])
        except Exception as e:
            sys.stderr.write(f"[Observer] {e}\n")
            return []


# ── PlannerAgent ──────────────────────────────────────────────────────────────

class PlannerAgent:
    """
    Turns raw signals into actionable memory entries with scope and expiry.
    Uses a smart model for reasoning about where and how long to store things.
    """

    SYSTEM = """\
You are the Planner in a project memory system for Claude Code.
Turn extracted signals into memory entries that future Claude sessions will act on.

For each signal produce one entry:
- type: "rule" | "decision" | "failure_pattern" | "agreement"
- content: a clear, direct, actionable instruction Claude should follow
- scope_path: relative path where this applies
    "."         → entire project (global)
    "src/api"   → only inside that folder
    "src/api/routes.py" → only alongside that file (use its directory)
- expiry_condition: when this rule expires
    "never"                        → permanent
    "branch X is merged"           → after a git event
    "file X is deleted"            → after a file disappears
    "task X is done"               → after a known task completes
- priority:
    "high"   → block repeat violations (PreToolUse guard)
    "medium" → surface at session start
    "low"    → background awareness only
- reason: one sentence explaining why this matters

Scoping rules:
- Concern about one specific file  → scope_path = that file's parent directory
- Concern about a module / folder  → scope_path = that folder
- Architecture / global decision   → scope_path = "."

Output ONLY valid JSON — no prose, no markdown:
{"entries": [{...}, ...]}

NEVER include secret values, API keys, tokens, passwords, or env variable values."""

    def run(self, signals: list, existing_rules: list) -> list:
        if not signals:
            return []
        try:
            resp = _client().messages.create(
                model=SMART_MODEL,
                max_tokens=2048,
                system=self.SYSTEM,
                messages=[{
                    "role": "user",
                    "content": (
                        f"Signals:\n{json.dumps(signals, indent=2)}\n\n"
                        f"Existing rules (last 20, for context):\n"
                        f"{json.dumps(existing_rules[-20:], indent=2)}"
                    )
                }],
            )
            return _extract_json(resp.content[0].text).get("entries", [])
        except Exception as e:
            sys.stderr.write(f"[Planner] {e}\n")
            return []


# ── ReviewerAgent ─────────────────────────────────────────────────────────────

class ReviewerAgent:
    """
    Validates proposed entries before writing (review mode).
    Guards tool calls against high-priority rule violations (block mode).
    """

    REVIEW_SYSTEM = """\
You are the Reviewer in a project memory system for Claude Code.
Validate proposed memory entries before they are written.

Reject any entry that:
1. Contains a secret — API key, token, password, env variable value, credential
2. Is identical or nearly identical to an existing rule
3. Is too vague to be actionable in a future session
4. References a path that clearly does not exist

For entries that contradict an existing rule, approve the new one and record
the old rule's id under "supersedes" so it gets removed.

Output ONLY valid JSON — no prose, no markdown:
{
  "approved": [{...entry...}],
  "rejected": [{"entry": {...}, "reason": "one-sentence reason"}],
  "supersedes": [{"entry_content": "...", "old_rule_id": "..."}]
}"""

    BLOCK_SYSTEM = """\
You guard a project against rule violations.
Decide whether a pending tool call violates a specific high-priority rule.
Block only when a written rule clearly forbids this exact action.
When in doubt, allow — false positives are disruptive.

Output ONLY valid JSON — no prose, no markdown:
{"block": true | false, "reason": "cite the rule verbatim if blocking, else empty string"}"""

    def review(self, proposed: list, existing_rules: list) -> dict:
        if not proposed:
            return {"approved": [], "rejected": [], "supersedes": []}
        try:
            resp = _client().messages.create(
                model=SMART_MODEL,
                max_tokens=2048,
                system=self.REVIEW_SYSTEM,
                messages=[{
                    "role": "user",
                    "content": (
                        f"Proposed entries:\n{json.dumps(proposed, indent=2)}\n\n"
                        f"Existing rules:\n{json.dumps(existing_rules, indent=2)}"
                    )
                }],
            )
            result = _extract_json(resp.content[0].text)
            return {
                "approved": result.get("approved", []),
                "rejected": result.get("rejected", []),
                "supersedes": result.get("supersedes", []),
            }
        except Exception as e:
            sys.stderr.write(f"[Reviewer.review] {e}\n")
            return {"approved": [], "rejected": [], "supersedes": []}

    def should_block(self, tool_name: str, tool_input: dict, rules: list) -> tuple:
        """Return (block: bool, reason: str). Called from PreToolUse."""
        high_rules = [r for r in rules if r.get("priority") == "high"]
        if not high_rules:
            return False, ""
        try:
            resp = _client().messages.create(
                model=FAST_MODEL,
                max_tokens=256,
                system=self.BLOCK_SYSTEM,
                messages=[{
                    "role": "user",
                    "content": (
                        f"Tool: {tool_name}\n"
                        f"Input: {json.dumps(tool_input)}\n\n"
                        f"High-priority rules:\n{json.dumps(high_rules, indent=2)}"
                    )
                }],
            )
            result = _extract_json(resp.content[0].text)
            return result.get("block", False), result.get("reason", "")
        except Exception as e:
            sys.stderr.write(f"[Reviewer.block] {e}\n")
            return False, ""


# ── BuilderAgent ──────────────────────────────────────────────────────────────

class BuilderAgent:
    """
    Merges approved entries into scoped CLAUDE.md files.
    Replaces contradicted or retired rules rather than appending.
    """

    SYSTEM = """\
You are the Builder in a project memory system for Claude Code.
Merge new memory entries into an existing CLAUDE.md without creating noise.

Rules for merging:
- Group related instructions under short, scannable headings
- Replace a rule that is superseded; never append a contradiction
- Keep the file short — Claude reads it at session start, long files get skimmed
- Write each rule as a direct, actionable instruction for Claude
- Never duplicate a rule; never list the same instruction twice
- Remove every rule whose id appears in the "remove_ids" list

Output ONLY valid JSON — no prose, no markdown:
{"content": "...full updated CLAUDE.md text..."}

If there is nothing to change, output the original content unchanged."""

    def run(self, entries: list, existing: str, remove_ids: list) -> str:
        if not entries and not remove_ids:
            return existing
        try:
            resp = _client().messages.create(
                model=SMART_MODEL,
                max_tokens=4096,
                system=self.SYSTEM,
                messages=[{
                    "role": "user",
                    "content": (
                        f"Existing CLAUDE.md:\n{existing or '(empty)'}\n\n"
                        f"New entries to add:\n{json.dumps(entries, indent=2)}\n\n"
                        f"Rule IDs to remove: {remove_ids}"
                    )
                }],
            )
            result = _extract_json(resp.content[0].text)
            return result.get("content", existing)
        except Exception as e:
            sys.stderr.write(f"[Builder] {e}\n")
            return existing


# ── PrunerAgent ───────────────────────────────────────────────────────────────

class PrunerAgent:
    """
    Identifies and retires stale, expired, or duplicated rules.
    Called at the end of every Stop pipeline run.
    """

    SYSTEM = """\
You are the Pruner in a project memory system for Claude Code.
Identify rules that should be retired.

Retire a rule when:
- Its expiry_condition has been met (check the git status)
- The file or folder it references no longer exists in the file list
- It is an exact or near-exact duplicate of another rule in the list
- It references a task or branch that is clearly finished

Output ONLY valid JSON — no prose, no markdown:
{"retire": ["id1", "id2"], "reasons": {"id1": "one-sentence reason"}}

Output {"retire": [], "reasons": {}} when nothing should be retired."""

    def run(self, rules: list, git_st: str, files: list) -> dict:
        if not rules:
            return {"retire": [], "reasons": {}}
        try:
            resp = _client().messages.create(
                model=FAST_MODEL,
                max_tokens=512,
                system=self.SYSTEM,
                messages=[{
                    "role": "user",
                    "content": (
                        f"Rules:\n{json.dumps(rules, indent=2)}\n\n"
                        f"Git status:\n{git_st}\n\n"
                        f"Project files (sample):\n{json.dumps(files, indent=2)}"
                    )
                }],
            )
            result = _extract_json(resp.content[0].text)
            return {
                "retire": result.get("retire", []),
                "reasons": result.get("reasons", {}),
            }
        except Exception as e:
            sys.stderr.write(f"[Pruner] {e}\n")
            return {"retire": [], "reasons": {}}


# ── Shared pipeline ───────────────────────────────────────────────────────────

def _run_pipeline(hook_type: str, payload: dict, existing_rules: list) -> None:
    """
    Full memory pipeline:
      ObserverAgent → PlannerAgent → ReviewerAgent → PrunerAgent → BuilderAgent
    """
    observer = ObserverAgent()
    planner = PlannerAgent()
    reviewer = ReviewerAgent()
    builder = BuilderAgent()
    pruner = PrunerAgent()

    # 1. Observe: extract signals
    signals = observer.run(hook_type, payload)
    if not signals:
        return

    # 2. Plan: turn signals into typed memory entries
    entries = planner.run(signals, existing_rules)
    if not entries:
        return

    # 3. Review: reject secrets, duplicates, contradictions
    review = reviewer.review(entries, existing_rules)
    approved = review.get("approved", [])
    supersedes = review.get("supersedes", [])
    if not approved:
        return

    # 4. Prune: retire stale and expired rules
    prune = pruner.run(existing_rules, git_status(), project_files())
    retire_ids = prune.get("retire", [])
    supersede_ids = [s.get("old_rule_id", "") for s in supersedes if s.get("old_rule_id")]
    remove_ids = list(set(retire_ids + supersede_ids))

    # 5. Build: write approved entries into scoped CLAUDE.md files
    by_scope: dict = {}
    for entry in approved:
        scope = entry.get("scope_path", ".")
        by_scope.setdefault(scope, []).append(entry)

    for scope_path, group in by_scope.items():
        claude_md_path = Path(scope_path) / "CLAUDE.md"
        existing_text = read_claude_md(claude_md_path)
        updated = builder.run(group, existing_text, remove_ids)
        if updated and updated != existing_text:
            write_claude_md(claude_md_path, updated)

    # 6. Persist rules index
    ts = datetime.now(timezone.utc).isoformat()
    new_rules = [
        {"id": f"nst_{ts}_{i}", "timestamp": ts, **e}
        for i, e in enumerate(approved)
    ]
    kept = [r for r in existing_rules if r.get("id") not in set(remove_ids)]
    save_rules(kept + new_rules)

    # 7. Append to append-only event log
    append_event({
        "timestamp": ts,
        "hook": hook_type,
        "signals": len(signals),
        "approved": len(approved),
        "retired": len(retire_ids),
    })


# ── Hook handlers ─────────────────────────────────────────────────────────────

def handle_stop(data: dict) -> None:
    """
    End of session hook.
    Reads the conversation transcript and distils memory from what was decided,
    agreed, or went wrong during the session.
    """
    ensure_memory()
    existing = load_rules()

    # Read recent transcript messages for context
    transcript_path = data.get("transcript_path", "")
    messages = read_transcript(transcript_path) if transcript_path else []

    payload = {
        "transcript_messages": messages,
        "session_id": data.get("session_id", ""),
    }
    _run_pipeline("stop", payload, existing)


def handle_post_tool_use(data: dict) -> None:
    """
    After-tool-use hook.
    Only fires the memory pipeline when the tool call failed — captures failure
    patterns so the same mistake is not repeated in a later session.
    """
    result = data.get("tool_result", {})
    is_failure = (
        result.get("exit_code", 0) != 0
        or result.get("is_error", False)
        or "error" in str(result).lower()
    )
    if not is_failure:
        return
    ensure_memory()
    _run_pipeline("post_tool_use_failure", data, load_rules())


def handle_pre_tool_use(data: dict) -> None:
    """
    Before-tool-use hook.
    Checks the pending tool call against high-priority rules.
    If a rule is violated, writes a block decision to stdout so Claude Code
    cancels the action and shows the reason.
    """
    rules = load_rules()
    if not rules:
        return

    block, reason = ReviewerAgent().should_block(
        data.get("tool_name", ""),
        data.get("tool_input", {}),
        rules,
    )
    if block:
        # Claude Code reads stdout for block decisions
        print(json.dumps({"decision": "block", "reason": reason}))


# ── Entry point ───────────────────────────────────────────────────────────────

if __name__ == "__main__":
    hook = sys.argv[1] if len(sys.argv) > 1 else "stop"

    raw = ""
    if not sys.stdin.isatty():
        raw = sys.stdin.read()
    try:
        hook_data = json.loads(raw) if raw.strip() else {}
    except json.JSONDecodeError:
        hook_data = {}

    try:
        if hook == "stop":
            handle_stop(hook_data)
        elif hook == "post_tool_use":
            handle_post_tool_use(hook_data)
        elif hook == "pre_tool_use":
            handle_pre_tool_use(hook_data)
    except Exception as e:
        # Hooks must not crash Claude Code — log to stderr and exit cleanly
        sys.stderr.write(f"[never-say-it-twice:{hook}] {e}\n")
        sys.exit(0)
