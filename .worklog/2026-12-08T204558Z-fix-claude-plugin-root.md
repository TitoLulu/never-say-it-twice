**Their words:** [pasted: env var dump from /tmp/nst-env.txt showing CLAUDE_PLUGIN_ROOT, VSCODE_GIT_ASKPASS_NODE, and CLAUDE_PLUGIN_DATA, about 3 lines]

**What I did:** Identified the correct env var as CLAUDE_PLUGIN_ROOT from the user's /tmp/nst-env.txt dump. Rewrote plugin.json hook commands to use python3 "$CLAUDE_PLUGIN_ROOT/agents.py" <hook>. Removed the debug env dump. Validated and committed.

**Files changed:**
- solution/.claude-plugin/plugin.json

**Where it stands:** Done. Plugin validates. User should re-run try-plugin to confirm hooks fire correctly.
