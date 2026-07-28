# Repo guide

A skills repo, distributed to every agent that reads the Agent Skills standard.

## Layout

- **`skills/`** — the source of truth. Portable `SKILL.md` files that Claude Code, Codex,
  Copilot, Cursor, Gemini CLI, OpenCode and Windsurf all read unmodified.
- **`plugins/`** — **generated**. The Claude Code plugin build, so the existing
  `/plugin install video-captions@katareayush` keeps working. Never edit by hand; run
  `python3 tools/sync.py` after changing `skills/`, and `--check` verifies it in CI.
- **`install.py`** — installs `skills/` into every agent found on the machine.
- **`docs/`** — the docs site (GitHub Pages).

## Working on this repo

Edit `skills/`, then run `python3 tools/sync.py`. If you change `SKILL.md`'s per-host
`| Host | Use |` table, check that both `tools/sync.py` and `install.py` still collapse it
correctly — they each rewrite that block for their target host.

The Python under `skills/video-captions/scripts/` is stdlib-only except `faster-whisper`,
which `setup.py` installs at runtime. Keep it that way: the scripts have to run before any
dependency is guaranteed to exist.
