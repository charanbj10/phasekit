---
name: phases
description: Keeps very large projects going across many sessions. Use ONLY when the user continues a project saved in .phasekit/, asks to save progress, asks for a sub session (create, reuse, list, open), or starts work clearly too large for one chat, such as several days across many parts of a codebase. Never use for questions, explanations, bug fixes, or small and medium features, even with several steps. Those belong in the normal chat.
allowed-tools:
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" list)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" usage)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" wait *)
  - Bash(python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py" open *)
---

# Large projects

## Choose the cheapest way first

1. **Questions, fixes, small and medium features: just do them in this chat.** No plan, no sub session, no phasekit files. This stays true in a project that already uses phasekit. A medium feature cost 3.6 times more tokens when it was split into sessions.
2. **Work too large for one chat:** keep working in this chat, with a saved plan and progress (below). This is the default for large projects.
3. **A sub session:** only for a large, separate part of the project that will be worked on again and again, such as payments, or when the user asks for one. Never for a single small task, unless the user asks.

If you are unsure between 1 and 2, choose 1. You can save progress later if the work grows.

## Plan

For a large project, agree on the approach with the user, then write `.phasekit/plan.md`. Every session reads it, so keep it under 60 lines.

```
# Online shop

## Goal
Two or three sentences.

## Rules
- Constraints for all work.

## Areas
- Payments: services/payments/
- Search: services/search/

## Steps
- [x] 1. Payment gateway
- [ ] 2. Refunds
```

- List areas and their folders, never single files. Files change too often, and search finds them.
- Put rules and decisions that matter to one area only in a short `CLAUDE.md` inside that area's folder, because Claude Code loads it only for work there. Ask before changing a `CLAUDE.md` that already exists.
- Tick steps as they are finished.

If a graphify graph exists (`graphify-out/graph.json`), use the `graphify query` command to find code before searching the files.

## Save progress

Do this when the user asks, or at a good stopping point once phasekit has warned that the chat is big. Write `.phasekit/progress.md` in under 300 words, replacing the old one:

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

Then tell the user to type `/clear` and `continue`. A new chat gets this file automatically.

## Continue

The saved progress is already in your context after a new start. Say in two lines where things stand, then do the next step. Read the plan only if you need it.

## Sub sessions

The script is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/phasekit.py"`, written below as `phasekit`. Run it from the project folder, `${CLAUDE_PROJECT_DIR}`.

```
phasekit run "Shop - payments" - <<'EOF'
The full task, understandable without this chat. Combine related work into one task.
EOF
```

- Name it after the project and the area. The same name continues the same session, with its memory. The script starts a new one by itself when the old one is too big or too expensive to continue. `--keep` and `--fresh` override that.
- Always pass the task through a quoted heredoc, because the shell would change prices, backticks and quotes.
- Add `--accept-edits` only if the user allowed edits without asking.
- Run it as a background command with the longest timeout allowed, and tell the user the name. Do not poll it. If it ends without a result, run `phasekit wait NAME` in the same way.
- Sub sessions share the project files, so the script runs only one at a time.

Act on the result:

- `DONE`: tell the user in a few lines what was done and any open issue. Do not read the changed files unless the user asks.
- `BLOCKED`: ask the user the question, then `run` the same name with the answer.
- `NEEDS USER`: it waits for a permission or an answer. Tell the user how to open it, then run `phasekit wait NAME --after-prompt` in the background. Never approve it for them.
- `STOPPED` or `BAD REPORT`: tell the user what happened and offer to `run` it again.

`phasekit list` shows every sub session, `phasekit open NAME` shows one in a new terminal tab, and `phasekit usage` shows the tokens used by the whole project.
