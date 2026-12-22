# phasekit

A Claude Code plugin that builds large features in **sub sessions**, so your main chat stays small.

Ask for a big feature as you normally would. Claude splits it into phases and opens a real, named Claude Code session for each one. Only a short summary comes back to your main chat.

**Status: early version (0.2.0).** Token savings have not been measured yet.

## Install

You need a recent Claude Code with background sessions (`claude --bg`), and `python3` on your PATH. In Claude Code:

```text
/plugin marketplace add charanbj10/phasekit
/plugin install phasekit@phasekit
```

Start a new session afterwards.

## Use

There are no commands to learn:

```text
Build a billing system with invoices, payments and refunds
```

Claude proposes phases and waits for your agreement. If it does not split a big task by itself, say "use phasekit for this". Small tasks work as usual.

## See the sub sessions

Every phase has its own session, named after the feature:

```text
Billing - phase 1 - Database models
Billing - phase 2 - API endpoints
```

- `claude -r` lists them, so you can open one and chat with it like any session.
- `claude agents` shows which are working, finished or waiting for you.

If a phase session needs a permission, your main chat tells you which one to open. Claude never approves it for you.

To continue the feature another day, start a **new** chat in the same project and type `continue`. Resuming the old main chat brings its whole history back.

## How it works

| Part | Job |
|---|---|
| `skills/phases/SKILL.md` | Tells the main session how to split and run a large feature |
| `prompts/phase.md` | The first message of every phase session |
| `scripts/phasekit.py` | Opens the named sessions, waits for them and checks their summaries |
| `SessionStart` hook | Tells a new chat which phase is next |

Everything is stored as text in your project. There is no server or database.

```text
.phasekit/
  plan.md          goal, rules, phases and decisions
  handoffs/01.md   short summary of each phase
  sessions.json    name and ID of each phase session
```

`sessions.json` only works on your computer, so add it to `.gitignore` if you commit this folder.

## Limits

- Phase sessions use tokens too. The benefit is that their file reads and test output are not sent again with every later message in your main chat. For small tasks this costs more than it saves.
- Phases run one at a time and edit your project folder directly, so each phase sees the previous one's work. Avoid editing the same files while a phase runs.
- The script checks a summary's shape and length, not whether it is correct. Review the code.
- Claude Code deletes old sessions after 30 days by default. The plan and summaries stay.

## Develop

```bash
claude --plugin-dir ./plugins/phasekit   # try local changes
python3 -m unittest discover tests       # uses a fake claude, costs nothing
claude plugin validate .
```
