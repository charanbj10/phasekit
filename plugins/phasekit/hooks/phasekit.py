#!/usr/bin/env python3
"""Claude Code hooks for phasekit. Reads the event as JSON on stdin.

SessionStart: tell Claude which feature is in progress and what comes next.
SubagentStop: check a phase worker's handoff, then tick the phase in the plan.
"""
import json
import os
import re
import sys
from pathlib import Path

MAX_WORDS = 400
SECTIONS = ["## Status", "## Done", "## Decisions", "## Files changed", "## Open issues"]
PHASE = re.compile(r"^- \[([ ~x])\] (\d+)\. (.+)$")
STATES = {" ": "todo", "~": "in progress", "x": "done"}


def read_phases(plan_text):
    """Return [(mark, number, title)] from lines like '- [~] 2. API endpoints'."""
    found = (PHASE.match(line.rstrip()) for line in plan_text.splitlines())
    return [(m[1], int(m[2]), m[3]) for m in found if m]


def session_start(root):
    plan = root / "plan.md"
    if not plan.exists():
        return None
    text = plan.read_text(encoding="utf-8")
    phases = read_phases(text)
    if not phases or all(mark == "x" for mark, _, _ in phases):
        return None
    title = next((l[2:].strip() for l in text.splitlines() if l.startswith("# ")), "feature")
    lines = [f"{n}. {t[:100]} ({STATES[mark]})" for mark, n, t in phases[:30]]
    note = (f"phasekit: this project has an unfinished feature, \"{title[:100]}\".\n"
            + "\n".join(lines)
            + "\nIf the user wants to continue it, use the phasekit:phases skill. "
              "If they ask for something else, do that and ignore this note.")
    return {"hookSpecificOutput": {"hookEventName": "SessionStart",
                                   "additionalContext": note}}


def check_handoff(path):
    """Return (status, problems)."""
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


def worker_tokens(transcript):
    """Best effort: the transcript format is internal to Claude Code."""
    contexts = {}
    try:
        with open(transcript, encoding="utf-8", errors="replace") as handle:
            for line in handle:
                try:
                    message = json.loads(line)["message"]
                    usage = message["usage"]
                    contexts[message["id"]] = sum(int(usage.get(k) or 0) for k in (
                        "input_tokens", "cache_creation_input_tokens",
                        "cache_read_input_tokens"))
                except (ValueError, KeyError, TypeError, AttributeError):
                    continue
    except (OSError, TypeError):
        return None
    if not contexts:
        return None
    return {"requests": len(contexts), "largest_context_tokens": max(contexts.values()),
            "input_tokens_processed": sum(contexts.values())}


def subagent_stop(root, event):
    plan = root / "plan.md"
    if not plan.exists():
        return None
    text = plan.read_text(encoding="utf-8")
    active = [n for mark, n, _ in read_phases(text) if mark == "~"]
    if len(active) != 1:
        return None  # cannot tell which phase this worker had
    number = active[0]
    path = root / "handoffs" / f"{number:02d}.md"
    status, problems = check_handoff(path)
    if problems:
        if event.get("stop_hook_active"):
            return None  # asked once already; never trap the worker in a loop
        return {"decision": "block",
                "reason": f"Fix .phasekit/handoffs/{number:02d}.md before you finish: "
                          + "; ".join(problems)}
    if status == "done":
        plan.write_text(re.sub(rf"(?m)^- \[~\] {number}\. ", f"- [x] {number}. ", text),
                        encoding="utf-8")
    tokens = worker_tokens(event.get("agent_transcript_path"))
    if tokens:
        with (root / "usage.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"phase": number, "status": status, **tokens}) + "\n")
    return None


def main():
    event = json.load(sys.stdin)
    project = os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or "."
    root = Path(project) / ".phasekit"
    name = event.get("hook_event_name")
    result = None
    if name == "SessionStart":
        result = session_start(root)
    elif name == "SubagentStop":
        result = subagent_stop(root, event)
    if result:
        print(json.dumps(result))


if __name__ == "__main__":
    main()
