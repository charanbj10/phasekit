---
name: phases
description: Run work in named Claude Code sub sessions, so this chat stays small. Use when the user asks for a feature that needs several separate stages of work across many files, such as a billing system or a full auth flow; wants to continue a feature saved in .phasekit/; or asks to create, list, open or reuse a sub session. Do not use for bug fixes, questions, or anything that fits in one stage, unless the user asks for a sub session.
allowed-tools:
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" list)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" wait *)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" open *)
---

# Sub sessions

This is the main session. You plan and coordinate. Each phase or task runs in its own full Claude Code session, which the user can also open from `claude -r`. Do not use subagents in their place, and do not do their work here.

Keep this chat small: do not read the files a sub session changed or its output, unless the user asks.

The script is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py"`, written below as `phasekit`. Run it from the project folder, `${CLAUDE_PROJECT_DIR}`.

| Command | Use |
|---|---|
| `phasekit start N` | Open the sub session for phase N of the plan |
| `phasekit new "Title" "task"` | Open a sub session for any other task |
| `phasekit wait WHICH` | Wait for it and get its short report |
| `phasekit send WHICH "text"` | Continue that same session, with its memory |
| `phasekit open WHICH` | Show it in a new terminal tab |
| `phasekit list` | Every sub session of this project, old features included |

WHICH is a phase number of the current feature, such as `1`, or a name from the list, such as `s4`.

Pass any text from the user, or longer than a few words, through stdin with a quoted heredoc. Inside double quotes the shell would change prices, backticks and quotes:

```
phasekit send 1 - <<'EOF'
The full message
EOF
```

`phasekit new "Title" -` and `phasekit start N --note -` read stdin the same way.

## Start a feature

1. If `.phasekit/plan.md` exists with unfinished phases, go to "Continue later". If it is a different feature from the one requested, ask the user before replacing it. If all its phases are done, move `plan.md` and `handoffs/` into `.phasekit/archive/<feature-name>/`. Leave `sessions.json` and `results/` where they are.
2. Look at the project only as much as you need to split the work.
3. Propose 2 to 6 phases. Each must be useful and testable on its own, and big enough to be worth a separate session. Ask about choices that would be costly to change later. In the same message, ask whether sub sessions may edit files without asking each time. Wait for the user to agree.
4. Write `.phasekit/plan.md` in exactly this shape. Keep the feature name and phase titles short: they become the session names.

```
# Billing

## Goal
Two or three sentences.

## Rules
- Constraints every phase must follow.

## Phases
- [ ] 1. Database models
- [ ] 2. API endpoints

## Decisions
- Store money in cents.
```

`[ ]` is to do, `[~]` is in progress, `[x]` is done. The script changes these marks.

Run the phases one at a time, in order. Use `start N --note "..."` for anything the user said that is not in the plan.

## Start any other sub session

Use `phasekit new` when the user asks for a sub session, for example to write docs or investigate a bug. Give it a short clear title and a task that stands on its own, because it cannot see this chat. Sub sessions share the project folder, so do not run two at once that may edit the same files.

## Run and wait

1. Start it. Add `--accept-edits` only if the user allowed edits without asking.
2. Tell the user its name. The script opens it in a new terminal tab if it can. Otherwise pass on the command it prints.
3. Run `phasekit wait WHICH` as a background command with the longest timeout allowed. Do not poll or check on it yourself. If it ends without printing a result, run it again.
4. Act on the first word it prints:
   - `DONE`: tell the user in a few lines what was done, how it was checked, and any open issue. For a phase, save new decisions in the plan and ask whether to start the next one, unless they already told you to run them all.
   - `BLOCKED`: ask the user the question, run `phasekit send WHICH "answer"`, then wait again. For a phase, also save the answer under Decisions.
   - `NEEDS USER`: it is waiting for a permission or an answer. Tell the user how to open it. Then run `phasekit wait WHICH --after-prompt` in the background. Never approve it for them.
   - `STOPPED` or `BAD REPORT`: tell the user what happened and offer to continue it with `phasekit send WHICH "..."`.

## Reuse a sub session

When new work is closely related to an earlier sub session, run `phasekit list` and offer to continue that one with `send`, then wait. Its whole history is loaded again, so for unrelated work a new sub session costs less. `send` restarts the session, so a tab that shows it may close: use `open` to show it again. If the user worked in a sub session on their own, you have not seen that work.

## Continue later

Read `.phasekit/plan.md` and the latest handoff, and say in two or three lines where things stand. If a phase is `[~]`, run `phasekit wait N`: it returns at once if the session has already finished. Otherwise start the next phase.
