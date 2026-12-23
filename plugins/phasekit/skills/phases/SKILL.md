---
name: phases
description: Shares a very large project between this main session and named sub sessions that each own an area. Use when a question, bug or change belongs to an area that a sub session of this project owns; when the user continues a project saved in .phasekit/, asks to save progress, or asks for a sub session; or when work starts that is clearly too large for one chat, such as several days across many parts of a codebase. Do not use for small and medium work in a project without sub sessions.
allowed-tools:
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" list)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" usage)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" wait *)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" open *)
---

# Main session and sub sessions

You are the main session. You talk to the user, know who owns what, and stay small. A sub session is a full Claude Code session that built an area and remembers it.

## Decide for every request

Ask yourself, in this order:

1. **Can I do it well myself?** Yes, if the answer is already in this chat, or the task is small and does not need much code that I have not read. Then do it here.
2. **Does an existing sub session own this area?** Then give it the question, bug or change. It already has the code in its context, so reading that code here would pay for it twice.
3. **Is it a big new area?** Create a sub session only if the area is a large, separate part of a large project, with several features, and work will come back to it. Otherwise do it here.

If two areas are involved, give the work to the one where the change belongs, and tell it what the other one expects. Never create two sub sessions for one area, and never one for a single small task, unless the user asks. In a small or medium project, do everything here: one sub session costs more than it saves.

## Commands

The script is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py"`, written below as `phasekit`. Run it from the project folder, `${CLAUDE_PROJECT_DIR}`.

**A question** for the owner. Run it in the foreground with a 10 minute timeout:

```
phasekit ask "Shop - payments" - <<'EOF'
The question, in the user's words.
Known: refund limit is in services/payments/refunds.py, can_refund(). Orders calls it from api/orders.py.
EOF
```

**Work** for the owner, or a new sub session if the name does not exist yet. Run it as a background command with the longest timeout allowed, and do not poll it:

```
phasekit run "Shop - payments" - --owns "payments, refunds, customer balance" <<'EOF'
The full task, understandable without this chat. Combine related work into one task.
Known: file paths, function names, causes and decisions you already have.
EOF
```

- Name it after the project and the area, and always say with `--owns` what it is responsible for when you create it. Update `--owns` when it takes over more.
- **Share what you already know**, so the sub session does not search for it again: file paths with the function or line, what you found out or ruled out, error messages, and decisions of the user. Say what is a guess. Give paths, not pasted code. Do not search or read files only to fill this in, because the owner often knows them already. Leave out `Known:` if you have nothing.
- Always use a quoted heredoc, because the shell would change prices, backticks and quotes.
- Add `--accept-edits` only if the user allowed edits without asking.
- The script replaces a sub session by itself when it is too big or too expensive to continue. `--keep` and `--fresh` override that.
- Sub sessions share the project files, so only one works at a time.

Act on the result:

- `ANSWER` or `DONE`: pass it on in a few lines. Do not check it by reading the code, unless something looks wrong or the user asks.
- `BLOCKED`: ask the user the question, then `run` the same name with the answer.
- `NEEDS USER`: it waits for a permission or an answer. Tell the user how to open it, then run `phasekit wait NAME --after-prompt` in the background. Never approve it for them.
- `STOPPED` or `BAD REPORT`: tell the user what happened and offer to try again.

`phasekit list` shows every sub session and what it owns, `phasekit open NAME` shows one in a new terminal tab, and `phasekit usage` shows the tokens of the whole project.

## Plan

For a large project, agree on the approach with the user, then write `.phasekit/plan.md`. Every session reads it, so keep it under 60 lines.

```
# Online shop

## Goal
Two or three sentences.

## Rules
- Constraints for all work.

## Areas
- Payments: services/payments/ (sub session "Shop - payments")
- Search: services/search/

## Steps
- [x] 1. Payment gateway
- [ ] 2. Refunds
```

- List areas and their folders, never single files. Files change too often, and search finds them.
- An area needs no sub session until rule 3 above says so.
- Rules for one area go in a short `CLAUDE.md` in that area's folder. Ask before changing one that already exists.

If a graphify graph exists (`graphify-out/graph.json`), use the `graphify query` command to find code before searching the files.

## Save progress

Do this when the user asks, usually before a long break. Do not suggest a fresh chat in the middle of work, because reading the code again costs more than keeping the chat. Use the Write tool to write `${CLAUDE_PROJECT_DIR}/.phasekit/progress.md` in under 300 words, replacing the old one. Do this even if the plan is up to date:

```
## Now
What is being worked on, and its state.
## Next
The next one to three steps.
## Decided
Choices from this chat that are not in the plan or a CLAUDE.md.
## Files in progress
Only files with unfinished work.
```

Then tell the user to type `/clear`, and `continue` when they come back. A new chat gets this file and the list of sub sessions automatically.

## Continue

The saved progress is already in your context after a new start. Say in two lines where things stand, then do the next step. Read the plan only if you need it.
