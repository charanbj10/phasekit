#!/usr/bin/env python3
"""phasekit: runs each phase of a feature in its own named Claude Code session.

  start N [--accept-edits] [--note TEXT]   open the session for phase N
  wait N [--after-prompt]                  wait for it, check and print its handoff
  send N TEXT                              continue that same session with a message
  note                                     SessionStart hook: tell Claude what is next
"""
import argparse
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(os.environ.get("CLAUDE_PROJECT_DIR") or ".") / ".phasekit"
PLAN = ROOT / "plan.md"
SESSIONS = ROOT / "sessions.json"
PROMPT = Path(__file__).resolve().parents[1] / "prompts" / "phase.md"
MAX_WORDS = 400
SECTIONS = ["## Status", "## Done", "## Decisions", "## Files changed", "## Open issues"]
PHASE = re.compile(r"^- \[([ ~x])\] (\d+)\. (.+)$")
STATES = {" ": "todo", "~": "in progress", "x": "done"}
POLL_SECONDS = float(os.environ.get("PHASEKIT_POLL_SECONDS", "5"))
# Phases run one after another on the same files, so they must share one folder.
SETTINGS = json.dumps({"worktree": {"bgIsolation": "none"}})


def fail(message):
    sys.exit(f"phasekit: {message}")


# --- plan -------------------------------------------------------------------

def read_plan():
    """Return (feature name, {number: (mark, title)})."""
    if not PLAN.exists():
        fail(f"{PLAN} does not exist. Write the plan first.")
    lines = PLAN.read_text(encoding="utf-8").splitlines()
    feature = next((l[2:].strip() for l in lines if l.startswith("# ")), "feature")
    found = (PHASE.match(line.rstrip()) for line in lines)
    return feature, {int(m[2]): (m[1], m[3]) for m in found if m}


def mark_phase(number, mark):
    text = PLAN.read_text(encoding="utf-8")
    PLAN.write_text(re.sub(rf"(?m)^- \[[ ~x]\] {number}\. ", f"- [{mark}] {number}. ", text),
                    encoding="utf-8")


# --- sessions ---------------------------------------------------------------

def load_sessions():
    return json.loads(SESSIONS.read_text(encoding="utf-8")) if SESSIONS.exists() else {}


def save_session(number, session):
    sessions = load_sessions()
    sessions[str(number)] = session
    SESSIONS.write_text(json.dumps(sessions, indent=2) + "\n", encoding="utf-8")


def get_session(number):
    session = load_sessions().get(str(number))
    if not session:
        fail(f"phase {number} has no session. Run: start {number}")
    return session


def claude(*args):
    try:
        return subprocess.run(["claude", *args], capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, cwd=ROOT.parent)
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


def look_up(short_id):
    """Return what Claude Code reports about a background session, or {}."""
    result = claude("agents", "--json", "--all")
    try:
        rows = json.loads(result.stdout)
    except ValueError:
        fail(f"could not list sessions:\n{(result.stdout + result.stderr).strip()}")
    return next((r for r in rows if r.get("id") == short_id), {})


def continue_session(number, text):
    session = get_session(number)
    session_id = session.get("session_id") or look_up(session["id"]).get("sessionId")
    if not session_id:
        fail(f"cannot find the session for phase {number}. Open it with: claude -r")
    # A session that is still open must be stopped, or resuming would make a copy.
    claude("stop", session["id"])
    session["id"] = open_in_background(["--resume", session_id], text,
                                       session["accept_edits"])
    session["session_id"] = session_id
    save_session(number, session)


# --- handoff ----------------------------------------------------------------

def handoff_path(number):
    return ROOT / "handoffs" / f"{number:02d}.md"


def check_handoff(number):
    """Return (status, problems)."""
    path = handoff_path(number)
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
        status = next((l.lower() for l in after if l), None)
        if status not in ("done", "blocked"):
            problems.append('the line under "## Status" must be only: done, or: blocked')
    return status, problems


# --- commands ---------------------------------------------------------------

def cmd_start(args):
    feature, phases = read_plan()
    if args.number not in phases:
        fail(f"phase {args.number} is not in the plan")
    mark, title = phases[args.number]
    if mark != " ":
        fail(f"phase {args.number} is {STATES[mark]}. To continue its session: "
             f"send {args.number} \"message\"")
    unfinished = [n for n, (m, _) in phases.items() if n < args.number and m != "x"]
    if unfinished:
        fail(f"phase {unfinished[0]} is not done yet")
    previous = f" and `.phasekit/handoffs/{args.number - 1:02d}.md`" if args.number > 1 else ""
    prompt = PROMPT.read_text(encoding="utf-8").format(
        number=args.number, feature=feature, title=title, previous=previous,
        max_words=MAX_WORDS, extra=f"\nFrom the user: {args.note}" if args.note else "")
    name = f"{feature[:40]} - phase {args.number} - {title[:40]}"
    handoff_path(args.number).parent.mkdir(parents=True, exist_ok=True)
    handoff_path(args.number).unlink(missing_ok=True)
    short_id = open_in_background(["--name", name], prompt, args.accept_edits)
    save_session(args.number, {"name": name, "id": short_id, "session_id": None,
                               "accept_edits": args.accept_edits})
    mark_phase(args.number, "~")
    print(f"Started session: {name}\nOpen it: claude attach {short_id}"
          f"\nOr pick it by name in: claude -r")


def wait_until_idle(number, after_prompt):
    """Return the session's state once it is no longer working."""
    session = get_session(number)
    skip_blocked = after_prompt
    while True:
        row = look_up(session["id"])
        if row.get("sessionId") and not session.get("session_id"):
            session["session_id"] = row["sessionId"]
            save_session(number, session)
        state = row.get("state", "gone")
        if state != "blocked":
            skip_blocked = False
        if state != "working" and not skip_blocked:
            return state, row
        time.sleep(POLL_SECONDS)


def cmd_wait(args):
    asked_to_fix = False
    while True:
        state, row = wait_until_idle(args.number, args.after_prompt and not asked_to_fix)
        session = get_session(args.number)
        status, problems = check_handoff(args.number)
        if state == "blocked" and problems:
            print(f"NEEDS USER: \"{session['name']}\" is waiting for: "
                  f"{row.get('waitingFor', 'input')}\n"
                  f"Open it: claude attach {session['id']}")
            return
        if state in ("failed", "stopped", "gone") and problems:
            print(f"STOPPED: \"{session['name']}\" is {state} without a valid handoff.\n"
                  f"See why: claude logs {session['id']}")
            return
        if not problems:
            break
        if asked_to_fix:
            print("BAD HANDOFF: " + "; ".join(problems))
            return
        asked_to_fix = True
        continue_session(args.number, f"Fix .phasekit/handoffs/{args.number:02d}.md: "
                                      + "; ".join(problems))
    if status == "done":
        mark_phase(args.number, "x")
    print(("PHASE DONE" if status == "done" else "PHASE BLOCKED, it has a question")
          + f": {session['name']}\n\n"
          + handoff_path(args.number).read_text(encoding="utf-8"))


def cmd_send(args):
    _, phases = read_plan()
    if args.number not in phases:
        fail(f"phase {args.number} is not in the plan")
    get_session(args.number)  # fail before touching any file
    handoff_path(args.number).unlink(missing_ok=True)
    continue_session(args.number, args.text + "\n\nWhen finished, write "
                     f".phasekit/handoffs/{args.number:02d}.md again in the same shape.")
    mark_phase(args.number, "~")
    print(f"Sent to: {get_session(args.number)['name']}")


def cmd_note(_args):
    if not PLAN.exists():
        return
    feature, phases = read_plan()
    if not phases or all(mark == "x" for mark, _ in phases.values()):
        return
    lines = [f"{n}. {t[:100]} ({STATES[m]})" for n, (m, t) in list(phases.items())[:30]]
    print(json.dumps({"hookSpecificOutput": {
        "hookEventName": "SessionStart",
        "additionalContext":
            f"phasekit: this project has an unfinished feature, \"{feature[:100]}\".\n"
            + "\n".join(lines)
            + "\nIf the user wants to continue it, use the phasekit:phases skill. If they "
              "ask for something else, or you were started for one phase, ignore this note."}}))


def main():
    parser = argparse.ArgumentParser(prog="phasekit", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(required=True, metavar="command")
    p = sub.add_parser("start")
    p.set_defaults(func=cmd_start)
    p.add_argument("number", type=int)
    p.add_argument("--accept-edits", action="store_true")
    p.add_argument("--note", default="")
    p = sub.add_parser("wait")
    p.set_defaults(func=cmd_wait)
    p.add_argument("number", type=int)
    p.add_argument("--after-prompt", action="store_true")
    p = sub.add_parser("send")
    p.set_defaults(func=cmd_send)
    p.add_argument("number", type=int)
    p.add_argument("text")
    sub.add_parser("note").set_defaults(func=cmd_note)
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
