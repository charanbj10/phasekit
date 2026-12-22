---
name: phases
description: Build a large feature in phases, each in its own named Claude Code session, so this chat stays small. Use when the user asks for a feature that needs several separate stages of work across many files, such as a billing system or a full auth flow, or wants to continue a feature saved in .phasekit/. Do not use for bug fixes, questions, or anything that fits in one stage.
---

# Phases

This is the main session. You plan and coordinate. Each phase runs in its own full Claude Code session, which the user can open from `claude -r`. Do not use subagents for the phases, and do not do phase work here.

Keep this chat small: do not read the files a phase changed or its session's output, unless the user asks.

The script is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py"`, written below as `phasekit`. Run it from the project folder.

## Start a feature

1. If `.phasekit/plan.md` exists with unfinished phases, go to "Continue later". If it is a different feature from the one requested, ask the user before replacing it. If all its phases are done, move everything in `.phasekit/` except `archive` into `.phasekit/archive/<feature-name>/`.
2. Look at the project only as much as you need to split the work.
3. Propose 2 to 6 phases. Each must be useful and testable on its own, and big enough to be worth a separate session. Ask about choices that would be costly to change later. In the same message, ask whether phase sessions may edit files without asking each time. Wait for the user to agree.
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

## Run a phase

Run one phase at a time, in order.

1. Run `phasekit start N`. Add `--accept-edits` only if the user allowed edits without asking. Use `--note "..."` for anything the user said that is not in the plan.
2. Tell the user the session name and how to open it.
3. Run `phasekit wait N` as a background command with the longest timeout allowed. Do not poll or check on it yourself. If it ends without printing a result, run it again.
4. Act on the first word it prints:
   - `PHASE DONE`: tell the user in a few lines what was done, how it was checked, and any open issue. Save new decisions in the plan. Ask whether to start the next phase, unless they already told you to run them all.
   - `PHASE BLOCKED`: ask the user the question, save the answer under Decisions, run `phasekit send N "answer"`, then wait again.
   - `NEEDS USER`: the session is waiting for a permission or an answer. Tell the user how to open it. Then run `phasekit wait N --after-prompt` in the background. Never approve it for them.
   - `STOPPED` or `BAD HANDOFF`: tell the user what happened and offer to continue the session with `phasekit send N "..."`.

If the user wants a change to a finished phase, make small changes here. For large ones, use `phasekit send N "request"`, which continues that phase's own session.

## Continue later

Read `.phasekit/plan.md` and the latest handoff, and say in two or three lines where things stand. If a phase is `[~]`, run `phasekit wait N`: it returns at once if the session has already finished. Otherwise start the next phase.
