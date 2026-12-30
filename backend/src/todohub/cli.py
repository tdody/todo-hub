"""`todohub` command line: one-time setup and checks.

    todohub init                 create the settings folder, config.toml and app.json
    todohub set-linear-key       store the Linear API key in the macOS Keychain
    todohub check                verify Linear, Claude Code and the config
    todohub list-tools gmail     ask Claude Code for a connector's exact tool names
    todohub install-schedule     run the sweep on weekdays at 8, 10, 12, 14 and 16 (launchd)
    todohub uninstall-schedule   stop the scheduled sweep
    todohub usage                how many times you used each page, action and key (--days 7: default 30)
    todohub demo                 open TodoHub on fictional data, with no key and no agent
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable

from keyring.errors import KeyringError

from . import agents, claude_code, schedule, stats, usage
from .config import Settings, ensure_home, get_linear_key, load_settings, set_linear_key
from .db import DB
from .linear import Linear, LinearError
from .selfcmd import self_command
from .sources import gh_state

CONNECTORS = {"gmail": "claude.ai Gmail", "slack": "claude.ai Slack", "grain": "claude.ai Grain",
              "hubspot": "claude.ai HubSpot"}


def broad_allow_rules(settings, path: Path | None = None) -> list[str]:
    """Allow rules in Claude Code's user settings that reach beyond the sweep's read-only tools."""
    path = path or Path.home() / ".claude" / "settings.json"
    try:
        rules = json.loads(path.read_text()).get("permissions", {}).get("allow", [])
    except (OSError, ValueError):
        return []
    read_only = (set(settings.slack_tools) | set(settings.gmail_tools) | set(settings.grain_tools)
                 | set(settings.calendar_tools) | set(settings.hubspot_tools))
    return [r for r in rules if isinstance(r, str) and r.startswith("mcp__") and r not in read_only]


def bypass_default(path: Path | None = None) -> bool:
    path = path or Path.home() / ".claude" / "settings.json"
    try:
        return json.loads(path.read_text()).get("permissions", {}).get("defaultMode") == "bypassPermissions"
    except (OSError, ValueError):
        return False


def cmd_init(_: argparse.Namespace) -> int:
    home = ensure_home()
    # Tells the desktop app how to start this backend (the Python of this install).
    (home / "app.json").write_text(json.dumps({"backend": self_command("api")}, indent=2))
    print(f"Settings folder: {home}")
    print(f"Edit {home / 'config.toml'} to change settings.")
    return 0


def cmd_set_linear_key(_: argparse.Namespace) -> int:
    key = getpass.getpass("Linear personal API key (input hidden): ").strip()
    if not key:
        print("No key entered.")
        return 1
    settings = load_settings()
    client = Linear(key)
    try:
        # Settings → Linear lists the teams only once a key is saved, so a key whose workspace lacks the
        # configured team (or with no team set yet) is saved too, with the teams to pick from.
        teams = client.teams()
        has_team = settings.team_key in {t["key"] for t in teams}
        meta = client.team_meta(settings.team_key, settings.client_label_group) if has_team else None
    except LinearError as exc:
        print(f"Key not saved: {exc}")
        return 1
    finally:
        client.close()
    set_linear_key(key)
    if meta:
        print(f"Saved. Team {settings.team_key}: {len(meta.states)} statuses, {len(meta.client_labels)} client labels.")
    elif not teams:
        print("Saved, but this key's Linear account isn't in any team. Join a team in Linear, then pick it in "
              "Settings → Linear.")
    else:
        gone = f"Team {settings.team_key} isn't in this key's workspace. " if settings.team_key else ""
        print(f"Saved. {gone}Pick your team in Settings → Linear: "
              + ", ".join(f"{t['key']} ({t['name']})" for t in teams))
    return 0


def check(settings: Settings, connect: Callable[[], Linear] | None = None) -> tuple[list[str], bool, str]:
    """What `todohub check` prints, whether all of it is OK, and the name of the Linear key's owner."""
    ok, out, viewer_name = True, [], ""
    out.append(f"Settings folder: {settings.home}")
    try:
        client = connect() if connect else Linear(get_linear_key())
        try:
            meta = client.team_meta(settings.team_key, settings.client_label_group)
            viewer_name = meta.viewer_name
            issues = client.my_open_issues()
        finally:
            client.close()
        statuses = {s["name"]: s["type"] for s in meta.states}
        out.append(f"Linear: OK, as {meta.viewer_name}. {len(issues)} open issues, {len(meta.client_labels)} client labels.")
        for setting in ("todo_state", "waiting_state", "done_state"):
            name = getattr(settings, setting)
            if name not in statuses:
                ok = False
                out.append(f"  ! No status named {name!r} (linear.{setting}). Statuses: {', '.join(statuses)}")
        if statuses.get(settings.done_state, "completed") != "completed":
            ok = False
            out.append(f"  ! {settings.done_state!r} (linear.done_state) isn't a completed status, so Mark done, ticks and "
                  "closes use the team's first completed status.")
    except (LinearError, RuntimeError, KeyringError) as exc:
        ok = False
        out.append(f"Linear: FAILED. {exc}")
    if settings.agent == "antigravity":
        agy = agents.find_agy(settings)
        if agy:
            out.append(f"Antigravity: {agy}")
        else:
            ok = False
            out.append(f"Antigravity: not found as {settings.agy_path!r}. Set sweep.agy_path in config.toml.")
    else:
        claude = claude_code.find_claude(settings)
        if claude:
            out.append(f"Claude Code: {claude}")
        else:
            ok = False
            out.append(f"Claude Code: not found as {settings.claude_path!r}. Set sweep.claude_path in config.toml.")
        risky = broad_allow_rules(settings)
        if not settings.restricted and (risky or bypass_default()):
            ok = False
            out.append("  ! restricted = false, and ~/.claude/settings.json pre-approves tools the sweep doesn't need"
                  + (" (defaultMode is bypassPermissions)" if bypass_default() else "") + ":")
            for rule in risky:
                out.append(f"      {rule}")
            out.append("    Set restricted = true in config.toml so sweeps ignore those settings.")
        elif risky:
            out.append(f"Claude Code settings: {len(risky)} broad allow rules, ignored by sweeps (restricted mode).")
    out.append(f"Sources on: {', '.join(settings.enabled_sources()) or 'none'}")
    if not settings.gmail_tools:
        out.append("  Gmail is off (gmail_tools = [] in config.toml).")
    if not settings.dev_tools:
        out.append("GitHub (gh): not used, Dev tools are off (Settings → You).")
    else:           # the Pull requests tab, and the review cards when github_reviews is on
        state = gh_state(settings)
        out.append("GitHub (gh): signed in" if state == "ok" else
              "GitHub (gh): not signed in. Run `gh auth login`." if state == "signed_out" else
              f"GitHub (gh): not found as {settings.gh_path!r}. The Pull requests tab and the review cards need it.")
    out.append(f"Schedule: {schedule.summary(settings) if schedule.installed() else 'not installed'}")
    return out, ok, viewer_name


def cmd_check(_: argparse.Namespace) -> int:
    lines, ok, _ = check(load_settings())
    print("\n".join(lines))
    return 0 if ok else 1


def cmd_list_tools(args: argparse.Namespace) -> int:
    settings = load_settings()
    connector = CONNECTORS[args.source]
    prompt = (
        f"List the exact names of every tool provided by the {connector} MCP server, one per line, "
        "with a short note on whether each one only reads or can change/send something. "
        "Do not call any of those tools."
    )
    return subprocess.call(
        [settings.claude_path, "-p", prompt, "--output-format", "text", "--max-turns", "5"],
        cwd=settings.sweep_dir,
    )


def cmd_connectors(args: argparse.Namespace) -> int:
    """The claude.ai connectors a sweep can see, and which of their tools only read (by name)."""
    from . import connectors
    settings = load_settings()
    if args.probe:
        for label, result in connectors.probe(settings):
            print(f"\n{label}:")
            if isinstance(result, str):
                print(f"   failed: {result}")
                continue
            print("   servers: " + (", ".join(f"{n} ({st})" for n, st in result["servers"]) or "none"))
            print("   tools:   " + ", ".join(f"{k} {v}" for k, v in sorted(result["tools"].items())))
        return 0
    report: dict = {}
    try:
        found = connectors.discover(settings, report=report)
    except connectors.DiscoveryError as exc:
        print(exc)
        return 1
    if args.debug:
        print("Start-up message, MCP servers: " + (", ".join(f"{n} ({st})" for n, st in report["servers"]) or "none"))
        print("Start-up message, tools: " + ", ".join(f"{k} {v}" for k, v in sorted(report["tools"].items())))
    if args.json:
        print(json.dumps(found, indent=2))
        return 0
    if not found:
        print("No claude.ai connectors found. Connect apps at claude.ai/settings/connectors, then try again.")
        return 1
    for c in found:
        tag = (f"built in as {c['builtin']}" if c["builtin"] else "blocked for sweeps" if c["denied"]
               else "no tools a sweep can see" if not c["tools"] else "not read by TodoHub yet")
        counts = {k: sum(t["kind"] == k for t in c["tools"]) for k in ("read", "unclear", "write")}
        print(f"\n{c['name']} ({tag}; status: {c['status'] or 'unknown'}): {len(c['tools'])} tools, "
              f"{counts['read']} read, {counts['unclear']} unclear, {counts['write']} write")
        if args.tools or not (c["builtin"] or c["denied"]):
            for t in c["tools"]:
                print(f"   {t['kind']:<8} {t['name']}")
    return 0


def cmd_install_schedule(_: argparse.Namespace) -> int:
    settings = load_settings()
    try:
        schedule.install(settings)
    except schedule.ScheduleError as exc:
        print(exc)
        return 1
    print(f"Scheduled: {schedule.summary(settings)} (your Mac's local time). If the Mac is asleep, the run happens on wake.")
    return 0


def cmd_uninstall_schedule(_: argparse.Namespace) -> int:
    schedule.uninstall()
    print("Schedule removed.")
    return 0


def cmd_usage(args: argparse.Namespace) -> int:
    first = datetime.now(stats.local_tz()).date() - timedelta(days=args.days - 1)
    counts = DB(load_settings().db_path).usage_counts(first.isoformat())
    print(f"Uses in the last {args.days} days, from {first}. The counts stay on this Mac.")
    for group, events in usage.EVENTS.items():
        print(f"\n{group}")
        for event in events:
            print(f"  {event:<30}{counts.get(event, 0):>6}")
    return 0


def cmd_demo(_: argparse.Namespace) -> int:
    print("If TodoHub is open already, quit it first: an open app only comes to the front.")
    # PyInstaller's variables name this command's own unpacked folder, which goes away when the command ends.
    env = {name: value for name, value in os.environ.items() if not name.startswith("_PYI_")}
    return subprocess.run(["open", "-a", "TodoHub", "--args", "--tab=demo"], env=env).returncode


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="todohub", description="TodoHub setup and checks.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init").set_defaults(fn=cmd_init)
    sub.add_parser("set-linear-key").set_defaults(fn=cmd_set_linear_key)
    sub.add_parser("check").set_defaults(fn=cmd_check)
    lt = sub.add_parser("list-tools")
    lt.add_argument("source", choices=sorted(CONNECTORS))
    lt.set_defaults(fn=cmd_list_tools)
    cn = sub.add_parser("connectors", help="claude.ai connectors the sweep can see, and their tools")
    cn.add_argument("--json", action="store_true")
    cn.add_argument("--tools", action="store_true", help="list tools for built-in and blocked connectors too")
    cn.add_argument("--debug", action="store_true", help="show what Claude Code reported at start-up")
    cn.add_argument("--probe", action="store_true", help="compare what Claude Code loads when started four ways")
    cn.set_defaults(fn=cmd_connectors)
    sub.add_parser("install-schedule").set_defaults(fn=cmd_install_schedule)
    sub.add_parser("uninstall-schedule").set_defaults(fn=cmd_uninstall_schedule)
    us = sub.add_parser("usage", help="how many times you used each page, action and key")
    us.add_argument("--days", type=int, default=30)
    us.set_defaults(fn=cmd_usage)
    sub.add_parser("demo", help="open TodoHub on fictional data").set_defaults(fn=cmd_demo)
    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
