**Their words:** `pip install anthropic && ./try-plugin ~/some-project`

**What I did:** Fixed unused `os` import in agents.py. Ran `pip3 install anthropic` — installed successfully as version 2.18.0. Verified SDK works (`messages.create` available). Found that `~/some-project` does not exist on the machine — it was used as a placeholder in the README example. Informed the user to provide a real project directory.

**Files changed:**
- solution/agents.py (removed unused `os` import)
- solution/requirements.txt (minor comment clarification)

**Where it stands:** Waiting for the user to provide a real project directory to run `./try-plugin` against.
