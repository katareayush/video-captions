#!/usr/bin/env python3
"""Install these skills into every agent on this machine.

    python3 install.py                 # detect installed agents, install into each
    python3 install.py --all           # install everywhere, detected or not
    python3 install.py --only codex    # just one host
    python3 install.py --project       # into ./.agents/skills, for this repo only
    python3 install.py --list          # show what's detected, change nothing
    python3 install.py --uninstall     # remove everything this script installed

Why this exists: Agent Skills is an open standard, so one SKILL.md serves Claude Code,
Codex, Copilot, Cursor, OpenCode, Windsurf and Gemini CLI. What is *not* standardised is
where each host looks and how each expands a path to a bundled script. This script
resolves both, per host, and bakes absolute paths in so nothing depends on a variable the
host may not define.

Stdlib only, Python 3.8+, no network access unless run outside a checkout.
"""
import argparse
import io
import os
import platform
import shutil
import stat
import sys
import tarfile
import urllib.request
from pathlib import Path

REPO = "katareayush/video-captions"
TARBALL = f"https://github.com/{REPO}/archive/refs/heads/main.tar.gz"
RAW_INSTALL = f"https://raw.githubusercontent.com/{REPO}/main/install.py"
HOME = Path.home()
SKILLS = ["video-captions", "seedgen"]

# A marker file inside each installed skill, so --uninstall only ever removes our own
# work and never a directory the user happened to put there.
STAMP = ".installed-by-video-captions"


class Host:
    """One agent, and where its skills live.

    `detect` are the paths whose existence means the agent is installed. `dest` is the
    skills root. `token` is what this host expands to the skill's own directory — used to
    rewrite the portable SKILL.md into something the host can actually resolve.
    """

    def __init__(self, key, label, dest, detect, token=None, note=None):
        self.key, self.label, self.dest = key, label, dest
        self.detect, self.token, self.note = detect, token, note

    def installed(self):
        return any(p.exists() for p in self.detect)


def hosts():
    """Every host we know how to reach, in the order we report them."""
    appdata = Path(os.environ.get("APPDATA", HOME / "AppData" / "Roaming"))
    win = platform.system() == "Windows"

    return [
        # The cross-agent convention. Codex, Copilot, Cursor and OpenCode all read it,
        # so one copy here serves four hosts — hence no per-agent duplicates below.
        Host("agents", "Codex · Copilot · Cursor · OpenCode",
             HOME / ".agents" / "skills",
             [HOME / ".agents", HOME / ".codex", HOME / ".cursor",
              HOME / ".config" / "github-copilot", HOME / ".config" / "opencode"],
             note="shared ~/.agents/skills — read by every Agent Skills host"),
        # No token: ${CLAUDE_PLUGIN_ROOT} is only defined for *plugin*-installed skills,
        # so a personal skill here gets the absolute path baked in instead.
        Host("claude", "Claude Code",
             HOME / ".claude" / "skills",
             [HOME / ".claude"],
             note="or install via the plugin marketplace instead — see README"),
        Host("gemini", "Gemini CLI",
             HOME / ".gemini" / "extensions",
             [HOME / ".gemini"],
             token="${extensionPath}",
             note="installed as a Gemini extension, with /captions and /seed commands"),
        Host("windsurf", "Windsurf",
             (appdata if win else HOME / ".codeium") / "windsurf" / "skills",
             [HOME / ".codeium", appdata / "Windsurf"]),
    ]


# --------------------------------------------------------------------------- source

def running_from_stdin():
    """True when piped in, e.g. `curl … | python3 - --only agents`.

    Python sets __file__ to the literal '<stdin>' in that case, which resolves to
    the current directory — so without this check the installer would try to install
    from whatever happens to be in the user's cwd.
    """
    path = globals().get("__file__")
    return path is None or path == "<stdin>" or not Path(path).exists()


def source_dir(tmp_holder):
    """The checkout to install from — this one, or a freshly downloaded copy.

    Lets the script work both as `git clone && python3 install.py` and as a one-liner
    piped straight from the web, where there is no repo around us at all.
    """
    if not running_from_stdin():
        here = Path(__file__).resolve().parent
        if (here / "skills" / "video-captions" / "SKILL.md").exists():
            return here

    print(f"Downloading {REPO}...")
    with urllib.request.urlopen(TARBALL) as response:
        payload = response.read()
    extract_to = Path(tmp_holder)
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        archive.extractall(extract_to)
    root = next(extract_to.iterdir())
    if not (root / "skills" / "video-captions" / "SKILL.md").exists():
        sys.exit("Downloaded archive did not contain skills/ — aborting.")
    return root


# --------------------------------------------------------------------------- writing

def portable_skill(text, scripts_token):
    """Rewrite the portable SKILL.md so this host can resolve bundled script paths.

    The canonical file spells out a per-host table because a human may read it directly.
    Once installed, the host is known, so we collapse that table to the one true answer.
    """
    table_start = text.find("| Host | Use |")
    if table_start == -1:
        return text
    table_end = text.find("\n\n", table_start)
    if table_end == -1:
        return text
    return text[:table_start] + f"`<SCRIPTS>` is: `{scripts_token}`" + text[table_end:]


def copy_skill(src, dest, scripts_token):
    """Copy one skill directory, rewriting SKILL.md for the destination host."""
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))

    skill_md = dest / "SKILL.md"
    scripts = scripts_token or str(dest / "scripts")
    skill_md.write_text(
        portable_skill(skill_md.read_text(encoding="utf-8"), scripts), encoding="utf-8"
    )

    for script in (dest / "scripts").glob("*.py"):
        script.chmod(script.stat().st_mode | stat.S_IXUSR)
    (dest / STAMP).write_text("Safe to delete. Marks this as installed by install.py.\n",
                              encoding="utf-8")


def gemini_manifest(dest, name, description):
    """Gemini wants a manifest per extension; ${extensionPath} does the path work."""
    import json
    (dest / "gemini-extension.json").write_text(json.dumps({
        "name": name,
        "version": "1.4.0",
        "description": description,
        "contextFileName": "SKILL.md",
    }, indent=2) + "\n", encoding="utf-8")


DESCRIPTIONS = {
    "video-captions": "Transcribe a video locally and burn accurately-timed captions into it.",
    "seedgen": "Generate a runnable, schema-aware test-data seed script for any repo.",
}


def install_host(host, src, dry=False):
    """Install every skill into one host. Returns the paths written."""
    written = []
    for name in SKILLS:
        skill_src = src / "skills" / name
        if not skill_src.exists():
            continue
        dest = host.dest / name
        if dry:
            written.append(dest)
            continue

        dest.parent.mkdir(parents=True, exist_ok=True)
        token = f"{host.token}/scripts" if host.token else None
        copy_skill(skill_src, dest, token)
        if host.key == "gemini":
            gemini_manifest(dest, name, DESCRIPTIONS[name])
            write_gemini_commands(dest, name)
        written.append(dest)
    return written


def write_gemini_commands(dest, name):
    """Gemini surfaces skills, but a slash command makes them discoverable in the menu."""
    commands = dest / "commands"
    commands.mkdir(exist_ok=True)
    if name == "video-captions":
        body = (
            'description = "Add burned-in captions to a video, in any style you describe."\n'
            'prompt = """\n'
            "Use the video-captions skill to caption the video the user names.\n"
            "Their request, which may describe the caption design in plain words: {{args}}\n"
            'Map that description onto the skill\'s flags and run the command.\n'
            '"""\n'
        )
    else:
        body = (
            'description = "Generate a runnable, schema-aware test-data seed script."\n'
            'prompt = """\n'
            "Use the seedgen skill on this repository.\n"
            "Locale / count / scope filters from the user: {{args}}\n"
            '"""\n'
        )
    (commands / ("captions.toml" if name == "video-captions" else "seed.toml")).write_text(
        body, encoding="utf-8")


# --------------------------------------------------------------------------- actions

def run_setup(dest):
    """Kick off dependency installation so the first caption run isn't the first surprise."""
    import subprocess
    setup = dest / "scripts" / "setup.py"
    if not setup.exists():
        return
    print("\nInstalling video-captions dependencies...\n")
    subprocess.run([sys.executable, str(setup)])


def do_list(all_hosts):
    print("Detected agents:\n")
    for host in all_hosts:
        mark = "✓" if host.installed() else "·"
        state = "found" if host.installed() else "not found"
        print(f"  {mark} {host.label:<42} {state}")
        print(f"      {host.dest}")
    print("\n  · MCP-only hosts (Zed, ChatGPT desktop, n8n, LM Studio) can't be detected.")
    print("    Run with --mcp to print their config snippet.")


def do_uninstall(all_hosts):
    removed = 0
    for host in all_hosts:
        for name in SKILLS:
            dest = host.dest / name
            if (dest / STAMP).exists():
                shutil.rmtree(dest)
                print(f"  removed {dest}")
                removed += 1
    launcher_dir = (Path(os.environ.get("LOCALAPPDATA", HOME)) / "video-captions" / "bin"
                    if platform.system() == "Windows" else HOME / ".local" / "bin")
    for candidate in (launcher_dir / "video-captions", launcher_dir / "video-captions.cmd"):
        if candidate.exists():
            candidate.unlink()
            print(f"  removed {candidate}")
            removed += 1
    print(f"\nRemoved {removed} item(s)." if removed else "\nNothing to remove.")


def print_mcp(src, all_hosts):
    """Print an MCP config block pointing at a copy that will still be there tomorrow.

    When piped from curl, `src` is a temp directory that vanishes the moment this
    process exits — so the payload has to be installed somewhere permanent before
    its path can go into anyone's config file.
    """
    shared = all_hosts[0].dest / "video-captions"
    if not (shared / "scripts" / "mcp_server.py").exists():
        print(f"Installing the server first (config needs a permanent path)...\n  {shared}\n")
        shared.parent.mkdir(parents=True, exist_ok=True)
        copy_skill(src / "skills" / "video-captions", shared, None)

    server = shared / "scripts" / "mcp_server.py"
    print("\nMCP config — for hosts with no Agent Skills support:\n")
    print("  Zed, Windsurf, Claude Desktop, n8n, LM Studio (JSON):")
    print('    "video-captions": {')
    print(f'      "command": "{sys.executable}",')
    print(f'      "args": ["{server}"]')
    print("    }\n")
    print("  Codex (~/.codex/config.toml):")
    print("    [mcp_servers.video-captions]")
    print(f'    command = "{sys.executable}"')
    print(f'    args = ["{server}"]\n')


def main():
    ap = argparse.ArgumentParser(description="Install these skills into every agent on this machine.")
    ap.add_argument("--only", action="append", metavar="HOST",
                    help="install into one host only (agents, claude, gemini, windsurf)")
    ap.add_argument("--all", action="store_true", help="install everywhere, even if undetected")
    ap.add_argument("--project", action="store_true",
                    help="install into ./.agents/skills for the current repo only")
    ap.add_argument("--list", action="store_true", help="show detected agents, change nothing")
    ap.add_argument("--uninstall", action="store_true", help="remove everything this script installed")
    ap.add_argument("--mcp", action="store_true", help="print MCP server config and exit")
    ap.add_argument("--no-deps", action="store_true", help="skip installing ffmpeg/faster-whisper")
    args = ap.parse_args()

    all_hosts = hosts()

    if args.list:
        do_list(all_hosts)
        return
    if args.uninstall:
        do_uninstall(all_hosts)
        return

    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        src = source_dir(tmp)

        if args.mcp:
            print_mcp(src, all_hosts)
            return

        if args.project:
            dest = Path.cwd() / ".agents" / "skills"
            host = Host("project", f"this repo ({Path.cwd().name})", dest, [])
            targets = [host]
        elif args.only:
            wanted = {h.lower() for h in args.only}
            targets = [h for h in all_hosts if h.key in wanted]
            unknown = wanted - {h.key for h in all_hosts}
            if unknown:
                sys.exit(f"Unknown host(s): {', '.join(sorted(unknown))}. "
                         f"Known: {', '.join(h.key for h in all_hosts)}")
        elif args.all:
            targets = all_hosts
        else:
            targets = [h for h in all_hosts if h.installed()]
            if not targets:
                print("No agents detected. Installing to the shared skills directory anyway,")
                print("which any Agent Skills host will pick up once installed.\n")
                targets = [all_hosts[0]]

        first_dest = None
        for host in targets:
            print(f"→ {host.label}")
            for dest in install_host(host, src):
                print(f"    {dest}")
                first_dest = first_dest or dest
            if host.note:
                print(f"    ({host.note})")

        if not args.no_deps and first_dest:
            captions = next((d for d in [h.dest / "video-captions" for h in targets]
                             if d.exists()), None)
            if captions:
                run_setup(captions)

        print("\nDone. Try it: open any agent above and say \"add captions to demo.mp4\".")
        # Piped users have no install.py on disk to re-run, so hand them the form
        # that actually works from where they are.
        if running_from_stdin():
            print(f"For MCP-only hosts: curl -fsSL {RAW_INSTALL} | python3 - --mcp")
        else:
            print("For MCP-only hosts, run: python3 install.py --mcp")


if __name__ == "__main__":
    main()
