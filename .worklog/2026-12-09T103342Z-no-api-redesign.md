**Their words:** adding api key seems to ask for adding more tokens,I get the Credit balance too low · Add funds: https://platform.claude.com/settings/billing

**What I did:** Redesigned the plugin to require zero external API calls. Hooks now capture raw data to .memory/ using stdlib only (no anthropic SDK). Claude Code's own AI handles intelligence via an injected skill (skills/project-memory/SKILL.md). Moved CLAUDE.md to skills/ after validator warned it wouldn't be loaded from plugin root. Skills are auto-discovered from skills/ directory (no manifest entry needed). Fixed .gitignore to exclude venv/ and .memory/. Redacted personal paths from three worklog entries. All checks pass clean. Committed and pushed.

**Files changed:**
- solution/agents.py (full rewrite — no API calls)
- solution/skills/project-memory/SKILL.md (new — injected memory instructions)
- solution/.claude-plugin/plugin.json (removed skills entry — auto-discovered)
- solution/CLAUDE.md (removed — moved to skill)
- README.md (updated architecture description)
- .gitignore (new)
- 3 worklog entries (personal paths redacted)

**Where it stands:** Done. ./check passes clean. Pushed to GitHub. Ready to try with ./try-plugin.
