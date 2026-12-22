---
name: phases
description: Build a large feature in phases, each in its own context, so this chat stays small. Use when the user asks for a feature that needs several separate stages of work across many files, such as a billing system or a full auth flow, or wants to continue a feature saved in .phasekit/. Do not use for bug fixes, questions, or anything that fits in one stage.
---

# Phases

You manage the feature. The `phasekit:phase-worker` agent does the heavy work in its own context. Keep this chat small: do not read the files a worker changed or paste its output, unless the user asks.

## Start a feature

1. If `.phasekit/plan.md` exists with unfinished phases, go to "Run a phase". If it is a different feature from the one requested, ask the user before replacing it. If all its phases are done, move the old plan, handoffs and usage file into `.phasekit/archive/<feature-name>/`.
2. Look at the project only as much as you need to split the work.
3. Propose 2 to 6 phases. Each must be useful and testable on its own, and big enough to be worth a separate context. Ask about choices that would be costly to change later. Wait for the user to agree.
4. Write `.phasekit/plan.md` in exactly this shape. Hooks read the phase lines.

```
# Billing system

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

`[ ]` is to do, `[~]` is in progress, `[x]` is done.

## Run a phase

Run one phase at a time, in order.

1. Change its mark to `[~]`. Only one phase may have this mark.
2. Start `phasekit:phase-worker` with a short prompt: the phase number and title, plus anything the user said that is not in the plan. Do not repeat the plan.
3. When it returns, check the phase line in the plan:
   - `[x]`: the handoff passed its check. Continue to step 4.
   - `[~]`: read the handoff. If its status is `done` and it has every heading, the hooks are not running: mark the phase `[x]` yourself and tell the user once that hooks are off (they need `python3`). If it has a question, ask the user, save the answer under Decisions, then start a worker for the same phase again. If the handoff is missing or malformed, tell the user and run the worker again.
4. Tell the user in a few lines what was done, how it was checked, and any open issue. Save new decisions in the plan.
5. Ask whether to start the next phase, unless the user already told you to run them all.

If the user wants a change to a finished phase, make small changes here. For large ones, set the mark back to `[~]` and start a worker with the request.

## Continue later

Read `.phasekit/plan.md` and the latest handoff, say in two or three lines where things stand, then run the next phase. If a phase is `[~]` with no worker running, it was interrupted: start a worker for it and say that partial work may exist.

## Token numbers

If the user asks about tokens, read `.phasekit/usage.jsonl`. `largest_context_tokens` is roughly how large each worker's context became, which stayed out of this chat. Workers use tokens too, so do not call this number the saving.
