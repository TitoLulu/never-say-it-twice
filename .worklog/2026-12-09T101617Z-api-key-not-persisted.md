**Their words:** I added the api key via console export, test to confirm

**What I did:** Ran the stop hook from the hookdeck directory. ANTHROPIC_API_KEY still not found — sourcing ~/.zshrc also didn't find it. Diagnosed: "console export" means the user ran `export ANTHROPIC_API_KEY=...` in a terminal session only; this doesn't persist to ~/.zshrc and isn't visible to hook subprocesses or new shell invocations. Advised user to add the line permanently to ~/.zshrc.

**Files changed:** none

**Where it stands:** Waiting for user to add ANTHROPIC_API_KEY to ~/.zshrc permanently.
