#!/usr/bin/env python3
"""
Never Say It Twice — project memory plugin for Claude Code.

Architecture: hooks capture raw data with zero AI calls.
Claude Code's own AI processes the memory via the injected CLAUDE.md.

Agents (called by Claude Code itself via the injected CLAUDE.md):
  ObserverAgent  — extracts memory-worthy signals from raw captured data
  PlannerAgent   — decides type, scope, expiry condition, and priority
  ReviewerAgent  — rejects secrets, duplicates, and contradictions
  BuilderAgent   — merges entries into scoped CLAUDE.md files
  PrunerAgent    — retires stale and expired rules

Hook entry points (no API calls, fast):
  python3 agents.py stop           — capture raw session transcript
  python3 agents.py post_tool_use  — capture failure data
  python3 agents.py pre_tool_use   — block rule violations (keyword match)
"""

import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

# ── Memory paths (project root at runtime) ────────────────────────────────────
MEMORY_DIR = Path(".memory")
EVENTS_FILE = MEMORY_DIR / "events.jsonl"
RULES_FILE = MEMORY_DIR / "rules.json"
SESSIONS_FILE = MEMORY_DIR / "sessions.jsonl"
FAILURES_FILE = MEMORY_DIR / "failures.jsonl"


# ── Helpers ───────────────────────────────────────────────────────────────────

def ensure_memory() -> None:
    MEMORY_DIR.mkdir(exist_ok=True)
    for f, default in [
        (EVENTS_FILE, ""),
        (SESSIONS_FILE, ""),
        (FAILURES_FILE, ""),
        (RULES_FILE, "[]"),
    ]:
        if not f.exists():
            f.write_text(default)


def load_rules() -> list:
    ensure_memory()
    text = RULES_FILE.read_text().strip()
    try:
        return json.loads(text) if text else []
    except json.JSONDecodeError:
        return []


def append_jsonl(path: Path, entry: dict) -> None:
    with path.open("a") as f:
        f.write(json.dumps(entry) + "\n")


def read_transcript(transcript_path: str, last_n: int = 40) -> list:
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


# ── Hook handlers (zero AI calls) ────────────────────────────────────────────

def handle_stop(data: dict) -> None:
    """
    Capture the raw session transcript for Claude to process next session.
    No API calls — just appends to .memory/sessions.jsonl.
    """
    ensure_memory()
    transcript_path = data.get("transcript_path", "")
    messages = read_transcript(transcript_path) if transcript_path else []
    if not messages:
        return

    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "session_id": data.get("session_id", ""),
        "project": str(Path.cwd()),
        "messages": messages,
    }
    append_jsonl(SESSIONS_FILE, entry)
    append_jsonl(EVENTS_FILE, {
        "timestamp": entry["timestamp"],
        "hook": "stop",
        "messages_captured": len(messages),
    })


def handle_post_tool_use(data: dict) -> None:
    """
    Capture failure data immediately after a failed tool call.
    No API calls — just appends to .memory/failures.jsonl.
    """
    result = data.get("tool_result", {})
    is_failure = (
        result.get("exit_code", 0) != 0
        or result.get("is_error", False)
        or "error" in str(result.get("output", "")).lower()[:200]
    )
    if not is_failure:
        return

    ensure_memory()
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "tool": data.get("tool_name", ""),
        "input": data.get("tool_input", {}),
        "output": str(result.get("output", result))[:500],
        "exit_code": result.get("exit_code", -1),
    }
    append_jsonl(FAILURES_FILE, entry)
    append_jsonl(EVENTS_FILE, {
        "timestamp": entry["timestamp"],
        "hook": "post_tool_use_failure",
        "tool": entry["tool"],
    })


def handle_pre_tool_use(data: dict) -> None:
    """
    Block a tool call if it matches a high-priority rule.
    No API calls — keyword match against .memory/rules.json.
    """
    rules = load_rules()
    high_rules = [r for r in rules if r.get("priority") == "high"]
    if not high_rules:
        return

    tool_name = data.get("tool_name", "")
    tool_input_str = json.dumps(data.get("tool_input", {})).lower()

    for rule in high_rules:
        keywords = rule.get("block_keywords", [])
        if not keywords:
            # Fall back: check if the rule content keywords appear in the input
            keywords = re.findall(r'\b\w{4,}\b', rule.get("content", "").lower())
        if any(kw.lower() in tool_input_str for kw in keywords[:10]):
            print(json.dumps({
                "decision": "block",
                "reason": rule.get("content", "Blocked by a remembered rule."),
            }))
            return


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
        sys.stderr.write(f"[never-say-it-twice:{hook}] {e}\n")
        sys.exit(0)
