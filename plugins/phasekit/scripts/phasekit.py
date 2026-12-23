#!/usr/bin/env python3
"""phasekit: a main session that shares a very large project with named sub sessions.

  ask NAME QUESTION           ask the sub session that owns an area, and print its answer
  run NAME TASK [--owns TEXT] [--accept-edits] [--fresh | --keep]
                              give a task to the sub session NAME and wait for its report
  wait NAME [--after-prompt]  wait again, for example after a permission prompt
  open NAME                   show it in a new terminal tab
  list                        every sub session, what it owns, its state and size
  usage                       tokens used by every session of this project

`run` continues the sub session NAME if it exists, and creates it if not. It starts a
new one when continuing would cost more. TASK and QUESTION can be "-" to read stdin.
NAME can also be a reference from the list, such as s4.

Hooks: `note` tells a new chat where the project stands, `size` warns about a big chat.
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

import token_report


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
PROGRESS = ROOT / "progress.md"
SESSIONS = ROOT / "sessions.json"
NOTICES = ROOT / "notices.json"
PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "task.md"
MAX_WORDS = 300
SECTIONS = ["## Status", "## Done", "## Decisions", "## Files changed", "## Open issues"]
POLL_SECONDS = float(os.environ.get("PHASEKIT_POLL_SECONDS", "5"))
IDLE_SECONDS = float(os.environ.get("PHASEKIT_IDLE_SECONDS", "900"))
CACHE_SECONDS = 3600  # after about an hour, Claude must cache the whole chat again
# Sub sessions build on each other's files, so they must share one folder.
USE_KNOWN = "Start from the files and facts given here and in this chat, and search only for what is missing."
SETTINGS = json.dumps({"worktree": {"bgIsolation": "none"}, "env": {"PHASEKIT_SUB": "1"}})


def fail(message):
    sys.exit(f"phasekit: {message}")


def read_text(value):
    return sys.stdin.read().strip() if value == "-" else value


def size_limit():
    """Largest context, in tokens, before a fresh session is the better choice.

    Text in the cache is so cheap that keeping a chat costs less than reading the code
    again. So this is high, and only lower when the cache has expired (why_fresh).
    """
    try:
        return int(os.environ.get("PHASEKIT_LIMIT", "300000"))
    except ValueError:
        fail("PHASEKIT_LIMIT must be a whole number of tokens, such as 300000")


# --- the list of sub sessions -----------------------------------------------

def load_sessions():
    if not SESSIONS.exists():
        return []
    data = json.loads(SESSIONS.read_text(encoding="utf-8"))
    if isinstance(data, dict):  # written by phasekit 0.2
        data = [{**s, "ref": f"s{i}", "report": f".phasekit/handoffs/{int(number):02d}.md"}
                for i, (number, s) in enumerate(data.items(), 1)]
    return data


def save_session(session):
    sessions = [s for s in load_sessions() if s["ref"] != session["ref"]] + [session]
    sessions.sort(key=lambda s: int(s["ref"][1:]))
    ROOT.mkdir(exist_ok=True)
    SESSIONS.write_text(json.dumps(sessions, indent=2) + "\n", encoding="utf-8")


def tidy(name):
    return " ".join(name.split())[:80]


def find_session(name):
    """Return the newest sub session with this name or reference, or None."""
    wanted = tidy(name).casefold()
    found = [s for s in load_sessions() if wanted in (s["ref"], s["name"].casefold())]
    return found[-1] if found else None


def report_path(name, ref):
    """Name the report after the session, such as results/shop-payments.md."""
    slug = re.sub(r"[\W_]+", "-", name.casefold()).strip("-")[:60] or ref
    path = f".phasekit/results/{slug}.md"
    # Two different names, such as "A/B" and "A B", can give the same file name.
    taken = any(s["report"] == path and s["name"].casefold() != name.casefold()
                for s in load_sessions())
    return f".phasekit/results/{slug}-{ref}.md" if taken else path


def described(session):
    return session["name"] + (f" (owns: {session['owns']})" if session.get("owns") else "")


def require_session(name):
    session = find_session(name)
    if not session:
        fail(f"no sub session \"{name}\". Run: list")
    return session


# --- Claude Code ------------------------------------------------------------

def claude(*args):
    # Without this, a session started from inside Claude Code can be hidden in `claude -r`.
    env = {**os.environ, "CLAUDE_CODE_FORCE_SESSION_PERSISTENCE": "1"}
    try:
        return subprocess.run(["claude", *args], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, cwd=PROJECT, env=env)
    except FileNotFoundError:
        fail("the 'claude' command was not found")


def session_options(session):
    mode = ["--permission-mode", "acceptEdits"] if session["accept_edits"] else []
    return ["--name", session["name"], *mode, "--settings", SETTINGS]


def open_in_background(options, prompt):
    """Start or continue a background session and return its short id."""
    result = claude("--bg", *options, prompt)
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
    if row.get("sessionId") and row["sessionId"] != session["session_id"]:
        session["session_id"] = row["sessionId"]
        save_session(session)


def full_id(session):
    if not (session["session_id"] or "").startswith(session["id"]):
        remember_full_id(session, running_sessions().get(session["id"], {}))
    return session["session_id"]


def start_session(session, prompt):
    session["id"] = open_in_background(session_options(session), prompt)
    session["session_id"] = None
    save_session(session)
    print(f"Started {session['ref']}: {session['name']}", flush=True)
    if os.environ.get("PHASEKIT_OPEN") != "0":
        show(session, f"claude attach {session['id']}")


def continue_session(session, text, new_options=False):
    session_id = full_id(session)
    if not session_id:
        fail(f"cannot find \"{session['name']}\". Look for it in: claude -r")
    known = session["id"] in running_sessions()
    # A session that is still open must be stopped, or resuming would make a copy.
    claude("stop", session["id"])
    # Claude Code remembers the options of a background session. Passing them again also
    # makes a copy, with a new id, so do that only when they change or are not known.
    options = session_options(session) if new_options or not known else []
    session["id"] = open_in_background(["--resume", session_id, *options], text)
    save_session(session)
    print(f"Continued {session['ref']}: {session['name']}", flush=True)


def why_fresh(session):
    """Return why a new session is the better choice, or None to continue this one."""
    size, last_used = token_report.context_size(full_id(session))
    if size >= size_limit():
        return f"it is big ({size // 1000}k tokens)"
    # Once the cache has expired, continuing means paying for the whole chat again.
    if size >= size_limit() // 2 and time.time() - last_used > CACHE_SECONDS:
        return f"it is {size // 1000}k tokens and has not been used for over an hour"
    return None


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

def check_nobody_works():
    states = {i: row.get("state", "working") for i, row in running_sessions().items()
              if row.get("status") != "idle"}
    busy = next((s for s in load_sessions() if states.get(s["id"]) in ("working", "blocked")), None)
    if busy:
        fail(f"{busy['ref']} \"{busy['name']}\" is still {states[busy['id']]}. Sub sessions share "
             f"the project files, so finish it first: wait {busy['ref']}")


def cmd_ask(args):
    """Questions need no report file: the last reply is the answer."""
    session, question = require_session(args.name), read_text(args.question)
    if not question:
        fail("give a question")
    check_nobody_works()
    before = token_report.last_reply(full_id(session))
    continue_session(session, "Question from the main session. Answer in under 200 words and name the "
                     f"files. {USE_KNOWN} Do not change any files and do not write a report.\n\n{question}")

    def answer():
        found = token_report.last_reply(session["session_id"])
        return found if found != before else None

    row = wait_until_idle(session, False, answer)
    label = f"{session['ref']} \"{session['name']}\""
    if row["state"] == "blocked":
        print(f"NEEDS USER: {label} is waiting for: {row.get('waitingFor', 'input')}\n"
              f"Open it: claude attach {session['id']}")
        return
    if not answer():
        print(f"STOPPED: {label} is {row['state']} without an answer.\n"
              f"See why: claude logs {session['id']}")
        return
    print(f"ANSWER from {label}:\n\n{answer()[1]}")


def cmd_run(args):
    name, task = tidy(args.name), read_text(args.task)
    if not name or not task:
        fail("give a name and a task")
    old = find_session(name)
    check_nobody_works()

    reason = None
    if old and not args.keep:
        reason = "you asked for a new one" if args.fresh else why_fresh(old)
    if old and not reason:
        new_options = args.accept_edits and not old["accept_edits"]
        old["accept_edits"] = old["accept_edits"] or args.accept_edits
        if args.owns:
            old["owns"] = tidy(args.owns)
        report = PROJECT / old["report"]
        report.parent.mkdir(parents=True, exist_ok=True)
        last_report = report.read_text(encoding="utf-8") if report.exists() else None
        report.unlink(missing_ok=True)
        try:
            continue_session(old, f"New task from the main session:\n\n{task}\n\n{USE_KNOWN} When finished, "
                             f"write {old['report']} in the same shape as before: "
                             f"{', '.join(SECTIONS)}. Keep it under {MAX_WORDS} words.",
                             new_options)
        except SystemExit:
            if last_report is not None:  # nothing was sent, so keep the last report
                report.write_text(last_report, encoding="utf-8")
            raise
        return finish(old)

    ref = f"s{max((int(s['ref'][1:]) for s in load_sessions()), default=0) + 1}"
    name = old["name"] if old else name
    session = {"ref": ref, "name": name, "report": report_path(name, ref),
               "owns": tidy(args.owns or (old or {}).get("owns") or ""),
               "accept_edits": args.accept_edits}
    report = PROJECT / session["report"]
    report.parent.mkdir(parents=True, exist_ok=True)
    earlier = ""
    if old:
        print(f"New session for \"{old['name']}\", because {reason}.", flush=True)
        last_report = PROJECT / old["report"]
        previous = report.with_name(f"{report.stem}-previous.md")
        if last_report.exists():
            # Move it away, or it would be taken for the new session's report.
            last_report.replace(previous)
        if previous.exists():
            earlier = (f"\nAn earlier session did the previous work in this area. "
                       f"Its last report is `.phasekit/results/{previous.name}`.")
    if PLAN.exists():
        earlier += "\nThe project's goal, rules and areas are in `.phasekit/plan.md`."
    start_session(session, PROMPT.read_text(encoding="utf-8").format(
        title=session["name"], task=task, earlier=earlier, report=session["report"],
        max_words=MAX_WORDS))
    return finish(session)


def wait_until_idle(session, skip_blocked, ready):
    """Return Claude Code's row for the session once it is no longer working.

    A small model guesses the "state" from the last message, so it can be wrong. The
    "status" is a fact: an idle session whose result is there is done, whatever the state.
    """
    idle_since = None
    while True:
        row = running_sessions().get(session["id"], {"state": "closed"})
        row.setdefault("state", "working")
        remember_full_id(session, row)
        idle_since = (idle_since or time.time()) if row.get("status") == "idle" else None
        if idle_since and row["state"] in ("working", "blocked") and ready():
            return {**row, "state": "done"}
        if idle_since and row["state"] == "working" and time.time() - idle_since > IDLE_SECONDS:
            return {**row, "state": "done"}  # nothing happens any more
        if row["state"] != "blocked":
            skip_blocked = False
        if row["state"] != "working" and not skip_blocked:
            return row
        time.sleep(POLL_SECONDS)


def finish(session, after_prompt=False):
    """Wait for the session, check its report and print the result."""
    label = f"{session['ref']} \"{session['name']}\""
    asked_to_fix = False
    while True:
        row = wait_until_idle(session, after_prompt and not asked_to_fix,
                              lambda: not check_report(session)[1])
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
    print(("DONE: " if status == "done" else "BLOCKED, it has a question: ") + label
          + "\n\n" + (PROJECT / session["report"]).read_text(encoding="utf-8"))


def cmd_wait(args):
    finish(require_session(args.name), args.after_prompt)


def cmd_open(args):
    session = require_session(args.name)
    if session["id"] in running_sessions():
        show(session, f"claude attach {session['id']}")
    elif session["session_id"]:
        show(session, f"claude --resume {session['session_id']}")
    else:
        fail(f"cannot find \"{session['name']}\". Look for it in: claude -r")


def cmd_list(_args):
    sessions = load_sessions()
    if not sessions:
        print("No sub sessions yet.")
        return
    running = running_sessions()
    for session in sessions:
        row = running.get(session["id"], {})
        remember_full_id(session, row)
        size, _ = token_report.context_size(session["session_id"])
        print(f"{session['ref']:<5}{row.get('state', 'closed'):<9}"
              f"{f'{size // 1000}k' if size else '-':>6}  {described(session)}")


def cmd_usage(_args):
    token_report.report([str(PROJECT)])


# --- hooks ------------------------------------------------------------------

def is_sub_session(event):
    return (os.environ.get("PHASEKIT_SUB") == "1"
            or event.get("session_id") in [s["session_id"] for s in load_sessions()])


def cmd_note(_args):
    """SessionStart: tell a new chat where the project stands."""
    if not ROOT.is_dir() or is_sub_session(json.loads(sys.stdin.read() or "{}")):
        return
    parts = []
    if PROGRESS.exists():
        text = PROGRESS.read_text(encoding="utf-8").strip()
        parts.append("Saved progress (.phasekit/progress.md):\n" + text[:3000])
    elif PLAN.exists():
        parts.append("This project has a plan in .phasekit/plan.md.")
    newest = {session["name"].casefold(): session for session in load_sessions()}
    if newest:
        parts.append("Sub sessions of this project:\n"
                     + "\n".join(f"- {described(s)}" for s in list(newest.values())[-15:]))
    if parts:
        parts.append(
            "You are the main session. For each request, decide in this order: "
            "1. Can you do it well yourself with what is in this chat, or is it small? Do it. "
            "2. Does a sub session above own that area? Give it the question, bug or change with "
            "the phasekit:phases skill, instead of reading its code yourself. "
            "3. Is it a big new area? Create a sub session. Otherwise do it yourself.")
        print(json.dumps({"hookSpecificOutput": {
            "hookEventName": "SessionStart",
            "additionalContext": "phasekit: " + "\n\n".join(parts)}}))


def cmd_size(_args):
    """UserPromptSubmit: warn the user, not Claude, when a project chat gets big."""
    event = json.loads(sys.stdin.read() or "{}")
    if not PLAN.exists() or is_sub_session(event):
        return
    size, _ = token_report.context_size_of(event.get("transcript_path"))
    notices = json.loads(NOTICES.read_text(encoding="utf-8")) if NOTICES.exists() else {}
    last = notices.get(event.get("session_id"), 0)
    if size < size_limit() or size < last + 50_000:  # remind again only after real growth
        return
    NOTICES.write_text(json.dumps({event.get("session_id"): size}), encoding="utf-8")
    print(json.dumps({"systemMessage":
                      f"phasekit: this chat is {size // 1000}k tokens. You can keep working. Before a "
                      "long break, say \"save progress\", then type /clear, and later \"continue\"."}))


def main():
    parser = argparse.ArgumentParser(prog="phasekit", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(required=True, metavar="command")

    def command(name, func):
        p = sub.add_parser(name)
        p.set_defaults(func=func)
        return p

    p = command("run", cmd_run)
    p.add_argument("name")
    p.add_argument("task")
    p.add_argument("--owns", help="what this session is responsible for, in a few words")
    p.add_argument("--accept-edits", action="store_true")
    which = p.add_mutually_exclusive_group()
    which.add_argument("--fresh", action="store_true", help="always start a new session")
    which.add_argument("--keep", action="store_true", help="always continue the old session")
    p = command("ask", cmd_ask)
    p.add_argument("name")
    p.add_argument("question")
    p = command("wait", cmd_wait)
    p.add_argument("name")
    p.add_argument("--after-prompt", action="store_true")
    command("open", cmd_open).add_argument("name")
    for name, func in (("list", cmd_list), ("usage", cmd_usage),
                       ("note", cmd_note), ("size", cmd_size)):
        command(name, func)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
