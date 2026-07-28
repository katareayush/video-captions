#!/usr/bin/env python3
"""Regenerate the Claude Code plugin build from the canonical skills/.

    python3 tools/sync.py            # rewrite plugins/
    python3 tools/sync.py --check    # fail if plugins/ is stale (for CI)

skills/ is the source of truth: portable Agent Skills that Codex, Copilot, Cursor,
Gemini CLI and OpenCode read as-is. plugins/ is a derived artifact that exists purely so
the existing `/plugin install video-captions@katareayush` keeps working for people who
already have it. Editing plugins/ by hand will be overwritten — edit skills/ instead.

Two transforms happen here:
  1. `<SCRIPTS>` collapses to ${CLAUDE_PLUGIN_ROOT}/scripts, which Claude does expand
     for plugin-installed skills (unlike personal ones in ~/.claude/skills).
  2. seedgen additionally emits a /seed slash command, its original Claude shape.
"""
import argparse
import filecmp
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKILLS = ROOT / "skills"
PLUGINS = ROOT / "plugins"
CLAUDE_SCRIPTS = "${CLAUDE_PLUGIN_ROOT}/scripts"

IGNORE = shutil.ignore_patterns("__pycache__", "*.pyc", ".installed-by-video-captions")


def collapse_host_table(text, scripts):
    """Replace the portable per-host table with the one answer Claude needs."""
    start = text.find("| Host | Use |")
    if start == -1:
        return text
    end = text.find("\n\n", start)
    if end == -1:
        return text
    return text[:start] + f"`<SCRIPTS>` is: `{scripts}`" + text[end:]


def to_command(text):
    """Turn a SKILL.md back into a Claude slash-command file.

    Slash commands take arguments positionally via $ARGUMENTS, where a skill infers them
    from the conversation — so the frontmatter and the intro paragraph both change.
    """
    body = text.split("---", 2)[2].lstrip("\n") if text.startswith("---") else text
    body = body.split("\n", 1)[1] if body.startswith("# ") else body  # drop the H1
    body = body.replace(
        "If the user supplied arguments (a locale, a count, a scope), treat them as the "
        "request/filters; otherwise use the defaults noted in step 3.",
        "User request/filters: **$ARGUMENTS**",
    )
    body = body.replace(
        "Parse the user's argument for", "Parse $ARGUMENTS for"
    ).replace(
        "in `references/locales.md` (in this skill's own directory — "
        "`${CLAUDE_PLUGIN_ROOT}/references/locales.md` on Claude Code, "
        "`${extensionPath}/references/locales.md` on Gemini CLI)",
        "at `${CLAUDE_PLUGIN_ROOT}/references/locales.md`",
    )
    return (
        "---\n"
        "description: Analyze the repo and generate a runnable, schema-aware test-data seed script.\n"
        'argument-hint: "[locale/filter] [count] e.g. indian 50 users, web3 only, us"\n'
        "---\n\n" + body.lstrip("\n")
    )


def build(dest_root):
    """Write the whole plugins/ tree into dest_root."""
    # --- video-captions: skill + scripts, paths rewritten for the plugin runtime ---
    vc = dest_root / "video-captions"
    skill_dir = vc / "skills" / "video-captions"
    skill_dir.mkdir(parents=True, exist_ok=True)

    src = SKILLS / "video-captions"
    skill_dir.joinpath("SKILL.md").write_text(
        collapse_host_table(src.joinpath("SKILL.md").read_text(encoding="utf-8"), CLAUDE_SCRIPTS),
        encoding="utf-8",
    )
    shutil.copytree(src / "scripts", vc / "scripts", ignore=IGNORE, dirs_exist_ok=True)
    shutil.copy2(src / "requirements.txt", vc / "requirements.txt")

    # --- seedgen: both shapes, because /seed is what existing users type ---
    sg = dest_root / "seedgen"
    (sg / "commands").mkdir(parents=True, exist_ok=True)
    sg_skill = sg / "skills" / "seedgen"
    sg_skill.mkdir(parents=True, exist_ok=True)

    src = SKILLS / "seedgen"
    text = src.joinpath("SKILL.md").read_text(encoding="utf-8")
    (sg / "commands" / "seed.md").write_text(to_command(text), encoding="utf-8")
    sg_skill.joinpath("SKILL.md").write_text(text, encoding="utf-8")
    for target in (sg / "references", sg_skill / "references"):
        shutil.copytree(src / "references", target, ignore=IGNORE, dirs_exist_ok=True)


def preserved_files():
    """Hand-written files inside plugins/ that build() doesn't generate."""
    return [p for p in PLUGINS.rglob("*")
            if p.is_file() and (p.name == "README.md" or ".claude-plugin" in p.parts)]


def main():
    ap = argparse.ArgumentParser(description="Regenerate plugins/ from skills/.")
    ap.add_argument("--check", action="store_true",
                    help="exit non-zero if plugins/ is out of date; change nothing")
    args = ap.parse_args()

    keep = {p: p.read_bytes() for p in preserved_files()}

    if args.check:
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            fresh = Path(tmp) / "plugins"
            build(fresh)
            stale = []
            for new in fresh.rglob("*"):
                if not new.is_file():
                    continue
                old = PLUGINS / new.relative_to(fresh)
                if not old.exists() or not filecmp.cmp(new, old, shallow=False):
                    stale.append(new.relative_to(fresh))
            if stale:
                print("plugins/ is out of date. Run: python3 tools/sync.py")
                for path in stale:
                    print(f"  {path}")
                sys.exit(1)
            print("plugins/ is in sync with skills/.")
        return

    for sub in ("video-captions", "seedgen"):
        for child in (PLUGINS / sub).glob("*"):
            if child.name not in {"README.md", ".claude-plugin"}:
                shutil.rmtree(child) if child.is_dir() else child.unlink()

    build(PLUGINS)
    for path, data in keep.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    print("Regenerated plugins/ from skills/.")


if __name__ == "__main__":
    main()
