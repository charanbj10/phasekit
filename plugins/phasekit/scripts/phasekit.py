#!/usr/bin/env python3
"""phasekit: runs work in named Claude Code sub sessions and keeps a list of them.

  start N [--accept-edits] [--note TEXT]    open the sub session for phase N
  new TITLE TASK [--accept-edits]           open a sub session for any other task
  wait WHICH [--after-prompt]               wait for it, check and print its report
  send WHICH TEXT                           continue the same sub session
  open WHICH                                show it in a new terminal tab
  list                                      show every sub session of this project
  note                                      SessionStart hook: tell Claude what exists

WHICH is a phase number of the current feature (1) or a name from the list (s4).
TEXT and TASK can be "-" to read them from stdin.
"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
import time
from pathlib import Path



def find_project():
    """The project folder, also when this runs from one of its subfolders."""
    if os.environ.get("CLAUDE_PROJECT_DIR"):
        return Path(os.environ["CLAUDE_PROJECT_DIR"]).resolve()
    here = Path.cwd()
    for folder in (here, *here.parents):
        if (folder / ".phasekit").is_dir():
            return folder
        if (folder / ".git").exists() or folder == Path.home():
            break
    return here


PROJECT = find_project()
ROOT = PROJECT / ".phasekit"
PLAN = ROOT / "plan.md"
SESSIONS = ROOT / "sessions.json"
PROMPTS = Path(__file__).resolve().parents[1] / "prompts"
MAX_WORDS = 400
SECTIONS = ["## Status", "## Done", "## Decisions", "## Files changed", "## Open issues"]
PHASE = re.compile(r"^- \[([ ~x])\] (\d+)\. (.+)$")
STATES = {" ": "todo", "~": "in progress", "x": "done"}
POLL_SECONDS = float(os.environ.get("PHASEKIT_POLL_SECONDS", "5"))
# Sub sessions build on each other's files, so they must share one folder.
SETTINGS = json.dumps({"worktree": {"bgIsolation": "none"}})


def fail(message):
    sys.exit(f"phasekit: {message}")


def read_text(value):
    return sys.stdin.read().strip() if value == "-" else value


# --- plan -------------------------------------------------------------------

def read_plan():
    """Return (feature name, {number: (mark, title)}), or (None, {}) without a plan."""
    if not PLAN.exists():
        return None, {}
    lines = PLAN.read_text(encoding="utf-8").splitlines()
    feature = next((line[2:].strip() for line in lines if line.startswith("# ")), "feature")
    found = (PHASE.match(line.rstrip()) for line in lines)
    return feature, {int(m[2]): (m[1], m[3]) for m in found if m}


def in_current_plan(session):
    """False for older features, also when the new one has the same name."""
    feature, phases = read_plan()
    if session["feature"] != feature or session["phase"] not in phases:
        return False
    return find_session(str(session["phase"]))["ref"] == session["ref"]


def mark_phase(session, mark):
    if in_current_plan(session):
        text = PLAN.read_text(encoding="utf-8")
        PLAN.write_text(re.sub(rf"(?m)^- \[[ ~x]\] {session['phase']}\. ",
                               f"- [{mark}] {session['phase']}. ", text), encoding="utf-8")


# --- the list of sub sessions -----------------------------------------------

def load_sessions():
    if not SESSIONS.exists():
        return []
    data = json.loads(SESSIONS.read_text(encoding="utf-8"))
    if isinstance(data, dict):  # written by phasekit 0.2
        feature, _ = read_plan()
        data = [{**s, "ref": f"s{i}", "feature": feature, "phase": int(number),
                 "report": f".phasekit/handoffs/{int(number):02d}.md"}
                for i, (number, s) in enumerate(data.items(), 1)]
    return data


def save_session(session):
    sessions = [s for s in load_sessions() if s["ref"] != session["ref"]] + [session]
    sessions.sort(key=lambda s: int(s["ref"][1:]))
    ROOT.mkdir(exist_ok=True)
    SESSIONS.write_text(json.dumps(sessions, indent=2) + "\n", encoding="utf-8")


def find_session(which):
    sessions = load_sessions()
    if which.isdigit():
        feature, _ = read_plan()
        found = [s for s in sessions if s["feature"] == feature and s["phase"] == int(which)]
    else:
        found = [s for s in sessions if s["ref"] == which]
    if not found:
        fail(f"no sub session \"{which}\". Run: list")
    return found[-1]


# --- Claude Code ------------------------------------------------------------

def claude(*args):
    # Without this, a session started from inside Claude Code can be hidden in `claude -r`.
    env = {**os.environ, "CLAUDE_CODE_FORCE_SESSION_PERSISTENCE": "1"}
    try:
        return subprocess.run(["claude", *args], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, cwd=PROJECT, env=env)
    except FileNotFoundError:
        fail("the 'claude' command was not found")


def open_in_background(options, prompt, accept_edits):
    """Start or continue a background session and return its short id."""
    mode = ["--permission-mode", "acceptEdits"] if accept_edits else []
    result = claude("--bg", *options, *mode, "--settings", SETTINGS, prompt)
    output = result.stdout + result.stderr
    found = re.search(r"backgrounded\s+\S+\s+([0-9a-f]{6,})", output)
    if result.returncode or not found:
        fail(f"Claude Code did not start the session:\n{output.strip()}")
    return found[1]


def running_sessions():
    """Return what Claude Code reports about background sessions, by short id."""
    result = claude("agents", "--json", "--all")
    try:
        return {row["id"]: row for row in json.loads(result.stdout) if row.get("id")}
    except ValueError:
        fail(f"could not list sessions:\n{(result.stdout + result.stderr).strip()}")


def remember_full_id(session, row):
    if row.get("sessionId") and not session["session_id"]:
        session["session_id"] = row["sessionId"]
        save_session(session)


def create(session, prompt):
    """Open a new sub session, add it to the list and show it in a tab."""
    report = PROJECT / session["report"]
    report.parent.mkdir(parents=True, exist_ok=True)
    report.unlink(missing_ok=True)
    session["id"] = open_in_background(["--name", session["name"]], prompt,
                                       session["accept_edits"])
    session["session_id"] = None
    save_session(session)
    mark_phase(session, "~")
    print(f"Started {session['ref']}: {session['name']}")
    if os.environ.get("PHASEKIT_OPEN") != "0":
        show(session, f"claude attach {session['id']}")


def next_ref():
    return f"s{max((int(s['ref'][1:]) for s in load_sessions()), default=0) + 1}"


def continue_session(session, text):
    session_id = session["session_id"] or running_sessions().get(session["id"], {}).get("sessionId")
    if not session_id:
        fail(f"cannot find \"{session['name']}\". Look for it in: claude -r")
    # A session that is still open must be stopped, or resuming would make a copy.
    claude("stop", session["id"])
    session["id"] = open_in_background(["--resume", session_id], text,
                                       session["accept_edits"])
    session["session_id"] = session_id
    save_session(session)


# --- terminal tabs ----------------------------------------------------------

ITERM = """on run argv
tell application "iTerm2" to tell current window
set newTab to (create tab with default profile)
tell current session of newTab to write text (item 1 of argv)
end tell
end run"""
MAC_TERMINAL = """on run argv
tell application "Terminal" to do script (item 1 of argv)
end run"""


def tab_command(title, command, env):
    """Return the command that opens a tab in the user's terminal, or None."""
    folder = str(PROJECT)
    in_folder = f"cd {shlex.quote(folder)} && {command}"
    if env.get("TMUX"):
        return ["tmux", "new-window", "-n", title[:30], "-c", folder, command]
    if env.get("TERM_PROGRAM") == "iTerm.app":
        return ["osascript", "-e", ITERM, in_folder]
    if env.get("TERM_PROGRAM") == "Apple_Terminal":
        return ["osascript", "-e", MAC_TERMINAL, in_folder]
    if env.get("WT_SESSION") and env.get("WSL_DISTRO_NAME"):
        return ["wt.exe", "-w", "0", "new-tab", "wsl.exe", "-d", env["WSL_DISTRO_NAME"],
                "--cd", folder, "bash", "-lic", command]
    if env.get("WT_SESSION"):
        return ["wt.exe", "-w", "0", "new-tab", "-d", folder, "cmd", "/k", command]
    if env.get("GNOME_TERMINAL_SCREEN"):
        return ["gnome-terminal", "--tab", f"--working-directory={folder}", "--",
                "bash", "-lc", command]
    return None


def show(session, command):
    tab = tab_command(session["name"], command, os.environ)
    if tab:
        try:
            if subprocess.run(tab, capture_output=True, timeout=15).returncode == 0:
                print("Opened it in a new terminal tab or window.")
                return
        except (OSError, subprocess.TimeoutExpired):
            pass
    print(f"To see it, run this in a new terminal tab: {command}")


# --- reports ----------------------------------------------------------------

def check_report(session):
    """Return (status, problems)."""
    path = PROJECT / session["report"]
    if not path.exists():
        return None, ["the file does not exist"]
    text = path.read_text(encoding="utf-8")
    lines = [line.strip() for line in text.splitlines()]
    problems = [f"missing heading: {s}" for s in SECTIONS if s not in lines]
    words = len(text.split())
    if words > MAX_WORDS:
        problems.append(f"it has {words} words, the limit is {MAX_WORDS}")
    status = None
    if "## Status" in lines:
        after = lines[lines.index("## Status") + 1:]
        status = next((line.lower() for line in after if line), None)
        if status not in ("done", "blocked"):
            problems.append('the line under "## Status" must be only: done, or: blocked')
    return status, problems


# --- commands ---------------------------------------------------------------

def cmd_start(args):
    feature, phases = read_plan()
    number = args.number
    if number not in phases:
        fail(f"phase {number} is not in {PLAN}")
    mark, title = phases[number]
    if mark != " ":
        fail(f"phase {number} is {STATES[mark]}. To continue it: send {number} \"message\"")
    unfinished = [n for n, (m, _) in phases.items() if n < number and m != "x"]
    if unfinished:
        fail(f"phase {unfinished[0]} is not done yet")
    note = read_text(args.note)
    report = f".phasekit/handoffs/{number:02d}.md"
    previous = f" and `.phasekit/handoffs/{number - 1:02d}.md`" if number > 1 else ""
    prompt = (PROMPTS / "phase.md").read_text(encoding="utf-8").format(
        number=number, feature=feature, title=title, previous=previous, report=report,
        max_words=MAX_WORDS, extra=f"\nFrom the user: {note}" if note else "")
    create({"ref": next_ref(), "name": f"{feature[:40]} - phase {number} - {title[:40]}",
            "feature": feature, "phase": number, "report": report,
            "accept_edits": args.accept_edits}, prompt)


def cmd_new(args):
    ref = next_ref()
    report = f".phasekit/results/{ref}.md"
    prompt = (PROMPTS / "task.md").read_text(encoding="utf-8").format(
        title=args.title, task=read_text(args.task), report=report, max_words=MAX_WORDS)
    create({"ref": ref, "name": args.title[:80], "feature": None, "phase": None,
            "report": report, "accept_edits": args.accept_edits}, prompt)


def wait_until_idle(session, skip_blocked):
    """Return Claude Code's row for the session once it is no longer working."""
    while True:
        row = running_sessions().get(session["id"], {"state": "closed"})
        row.setdefault("state", "working")
        remember_full_id(session, row)
        if row["state"] != "blocked":
            skip_blocked = False
        if row["state"] != "working" and not skip_blocked:
            return row
        time.sleep(POLL_SECONDS)


def cmd_wait(args):
    session = find_session(args.which)
    label = f"{session['ref']} \"{session['name']}\""
    asked_to_fix = False
    while True:
        row = wait_until_idle(session, args.after_prompt and not asked_to_fix)
        status, problems = check_report(session)
        if not problems:
            break
        if row["state"] == "blocked":
            print(f"NEEDS USER: {label} is waiting for: {row.get('waitingFor', 'input')}\n"
                  f"Open it: claude attach {session['id']}")
            return
        if row["state"] != "done":
            print(f"STOPPED: {label} is {row['state']} without a valid report.\n"
                  f"See why: claude logs {session['id']}")
            return
        if asked_to_fix:
            print(f"BAD REPORT: {label}: " + "; ".join(problems))
            return
        asked_to_fix = True
        continue_session(session, f"Fix {session['report']}: " + "; ".join(problems))
    if status == "done":
        mark_phase(session, "x")
    print(("DONE: " if status == "done" else "BLOCKED, it has a question: ") + label
          + "\n\n" + (PROJECT / session["report"]).read_text(encoding="utf-8"))


def cmd_send(args):
    session = find_session(args.which)
    if session["phase"] and not in_current_plan(session):
        # An older feature: its handoffs were archived, so report somewhere else.
        session["report"] = f".phasekit/results/{session['ref']}.md"
    text = (f"Message from the main session:\n\n{read_text(args.text)}\n\n"
            f"When finished, write {session['report']} in the same shape as before: "
            f"{', '.join(SECTIONS)}.")
    report = PROJECT / session["report"]
    report.parent.mkdir(parents=True, exist_ok=True)
    old_report = report.read_text(encoding="utf-8") if report.exists() else None
    report.unlink(missing_ok=True)
    try:
        continue_session(session, text)
    except SystemExit:
        if old_report is not None:  # nothing was sent, so keep the last report
            report.write_text(old_report, encoding="utf-8")
        raise
    mark_phase(session, "~")
    print(f"Sent to {session['ref']}: {session['name']}\n"
          f"To see it: open {session['ref']}")


def cmd_open(args):
    session = find_session(args.which)
    row = running_sessions().get(session["id"])
    remember_full_id(session, row or {})
    if not row and not session["session_id"]:
        fail(f"cannot find \"{session['name']}\". Look for it in: claude -r")
    show(session, f"claude attach {session['id']}" if row
         else f"claude --resume {session['session_id']}")


def cmd_list(_args):
    sessions = load_sessions()
    if not sessions:
        print("No sub sessions yet.")
        return
    running = running_sessions()
    for session in sessions:
        row = running.get(session["id"], {})
        remember_full_id(session, row)
        print(f"{session['ref']:<5}{row.get('state', 'closed'):<9}{session['name']}")


def cmd_note(_args):
    parts = []
    feature, phases = read_plan()
    if any(mark != "x" for mark, _ in phases.values()):
        lines = [f"{n}. {t[:100]} ({STATES[m]})" for n, (m, t) in list(phases.items())[:30]]
        parts.append(f"This project has an unfinished feature, \"{feature[:100]}\":\n"
                     + "\n".join(lines))
    sessions = load_sessions()
    if sessions:
        lines = [f"{s['ref']} {s['name']}" for s in sessions[-10:]]
        parts.append(f"It has {len(sessions)} saved sub sessions. The latest:\n" + "\n".join(lines))
    if parts:
        parts.append("Use the phasekit:phases skill if the user wants to continue the feature or "
                     "use a sub session. If they ask for something else, or you are a sub session "
                     "yourself, ignore this note.")
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "SessionStart",
                                                 "additionalContext": "phasekit: " + "\n\n".join(parts)}}))


def main():
    parser = argparse.ArgumentParser(prog="phasekit", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(required=True, metavar="command")

    def command(name, func):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        return p

    p = command("start", cmd_start)
    p.add_argument("number", type=int)
    p.add_argument("--accept-edits", action="store_true")
    p.add_argument("--note", default="")
    p = command("new", cmd_new)
    p.add_argument("title")
    p.add_argument("task")
    p.add_argument("--accept-edits", action="store_true")
    p = command("wait", cmd_wait)
    p.add_argument("which")
    p.add_argument("--after-prompt", action="store_true")
    p = command("send", cmd_send)
    p.add_argument("which")
    p.add_argument("text")
    command("open", cmd_open).add_argument("which")
    command("list", cmd_list)
    command("note", cmd_note)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
