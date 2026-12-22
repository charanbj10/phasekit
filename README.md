# phasekit

A Claude Code plugin that builds large features in **sub sessions**, so your main chat stays small.

Ask for a big feature as you normally would. Claude splits it into phases and opens a real, named Claude Code session for each one. Only a short summary comes back to your main chat.

**Status: early version (0.3.1).** Token savings have not been measured yet.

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

- A new sub session opens in a new tab in tmux, iTerm2, Windows Terminal and GNOME Terminal, and in a new window in macOS Terminal. Elsewhere, including the VS Code terminal, Claude gives you the command to run. To turn this off, set the environment variable `PHASEKIT_OPEN=0`.
- `claude -r` lists them, so you can open one and chat with it like any session.
- `claude agents` shows which are working, finished or waiting for you.

If a phase session needs a permission, your main chat tells you which one to open. Claude never approves it for you.

## Reuse them, or use them for anything

The main session keeps a list of every sub session in the project, including those from earlier features. Just ask:

```text
Show my sub sessions
Ask the database session to add a refunds table
Create a sub session to write the API docs
Open the docs session
```

Reusing a sub session loads its whole history again, so it suits related work. For unrelated work, a new one costs less.

## Continue later

To continue the feature another day, start a **new** chat in the same project and type `continue`. Resuming the old main chat brings its whole history back.

## How it works

| Part | Job |
|---|---|
| `skills/phases/SKILL.md` | Tells the main session how to split and run a large feature |
| `prompts/phase.md`, `prompts/task.md` | The first message of every sub session |
| `scripts/phasekit.py` | Opens the named sessions, keeps the list, waits for them and checks their reports |
| `SessionStart` hook | Tells a new chat which phase is next and which sub sessions exist |

Everything is stored as text in your project. There is no server or database.

```text
.phasekit/
  plan.md          goal, rules, phases and decisions
  handoffs/01.md   short summary of each phase
  results/s4.md    short report of each other task
  sessions.json    the list of sub sessions
```

`sessions.json` only works on your computer, so add it to `.gitignore` if you commit this folder.

## Limits

- Phase sessions use tokens too. The benefit is that their file reads and test output are not sent again with every later message in your main chat. For small tasks this costs more than it saves.
- Sub sessions edit your project folder directly, so each one sees the earlier work. Avoid editing the same files while one runs.
- Sending new work to a sub session restarts it, so a tab that shows it may close. Ask Claude to open it again.
- If you chat in a sub session yourself, the main session does not see it.
- The script checks a summary's shape and length, not whether it is correct. Review the code.
- Claude Code deletes old sessions after 30 days by default. The plan and summaries stay.

## Develop

```bash
claude --plugin-dir ./plugins/phasekit   # try local changes
python3 -m unittest discover tests       # uses a fake claude, costs nothing
claude plugin validate .
```

## License

[MIT](LICENSE)
