# phasekit

A Claude Code plugin for **very large projects**: work that lasts days or weeks and has several big areas.

Your chat is the **main session**. Big areas can get their own **sub session**: a real, named Claude Code session that builds the area, remembers it, and gets the later questions, bugs and changes about it.

```text
             main session
        (plans, knows who owns what)
        /          |           \
    Orders      Payments      Search
  sub session  sub session  sub session
```

For each request, the main session decides:

1. Can I do it well myself? Then it does it.
2. Does a sub session own this area? Then it asks that one.
3. Is it a big new area? Then it creates a sub session. Otherwise it does it itself.

## Why use it

- **Organised sessions.** Each big area of your project has its own named session, instead of everything in one long chat.
- **Reusable sub sessions.** A sub session stays after the work is done. Come back days later for a question, a bug or a new feature, and it still knows the area.
- **Useful on their own.** Each one is a normal Claude Code session. Open it from `claude -r` and work in it directly.
- **One place to talk.** Ask the main session, and it passes the work to the right owner.
- **Saved plan and progress.** The goal, rules, areas and next steps are in your project folder.

It is made for big projects. For small and medium work, normal Claude Code is enough.

**Status:** early version (0.5.1).

## Install

You need a recent Claude Code with background sessions (`claude --bg`), and `python3` on your PATH. In Claude Code:

```text
/plugin marketplace add charanbj10/phasekit
/plugin install phasekit@phasekit
```

Start a new session afterwards.

## Use

**Work in your normal chat.** For a very large project, Claude agrees a plan with you and saves it in `.phasekit/plan.md`. It creates sub sessions only when an area is big enough, and sends later work there by itself:

```text
You:   Refunds can be paid twice
Main:  asks "Shop - payments", which built refunds, and tells you the result
```

You can also decide yourself:

```text
Create a sub session for payments and add refunds
Ask the payments session why refunds are limited to 30 days
Show my sub sessions
Open the payments session
How many tokens has this project used?
```

Each one is a real Claude Code session with its own name, such as `Shop - payments`, so it also appears in `claude -r`. It opens in a new tab in tmux, iTerm2, Windows Terminal and GNOME Terminal, and in a new window in macOS Terminal. In other terminals, Claude gives you the command.

If a sub session needs a permission, your main chat tells you. Claude never approves it for you.

**Before a long break,** you can save where you are and come back to a small chat:

```text
You:  save progress
You:  /clear
You:  continue
```

## How it works

- **Ask the owner.** Questions, bugs and changes go to the sub session that built the area.
- **Share what is known.** The main session passes on file paths and facts it already has, so the sub session does not search for them again.
- **Short answers back.** The main session gets the result, not all the code.
- **Only when needed.** The main session does small work itself.
- **Fresh start for very big sessions.** A sub session is replaced at 300k tokens, or at 150k if it was not used for an hour. The new one keeps the name and reads the last report.
- **Areas, not files.** The plan lists folders such as `services/payments/`, and rules for one area go in a `CLAUDE.md` in that folder.
- **Graphify, if you have it.** With an existing graph, Claude asks it where code is before searching.

## Files

```text
.phasekit/
  plan.md          goal, rules, areas and steps
  progress.md      where you stopped
  results/shop-payments.md   last report of the "Shop - payments" sub session
  sessions.json    the list of sub sessions
```

Each sub session keeps one report, which its next report replaces. When a session is replaced, the last report is kept once as `shop-payments-previous.md`.

There is no server or database. If you commit this folder, leave out `sessions.json` and `notices.json`, which only work on your computer.

## Settings

| Environment variable | Default | Meaning |
|---|---|---|
| `PHASEKIT_LIMIT` | `300000` | Tokens before a chat counts as big |
| `PHASEKIT_OPEN` | on | Set to `0` to stop opening terminal tabs |

## Limits

- Claude decides when a project is large enough, so it can be wrong. Say "use phasekit" or "do not use phasekit" to decide yourself.
- A plugin cannot clear your chat, so you type `/clear`.
- Each sub session is a full Claude Code session, so it counts towards your Claude usage.
- Sub sessions run one at a time, because they edit the same folder.
- One very long task can still pass the size limit. It is checked between tasks.
- The size check and token report read Claude Code's internal transcripts, so an update can break them.
- Claude Code deletes old sessions after 30 days by default. The plan, progress and reports stay.

## Develop

```bash
claude --plugin-dir ./plugins/phasekit   # try local changes
python3 -m unittest discover tests       # uses a fake claude, costs nothing
claude plugin validate .
```

To compare the tokens of two folders:

```bash
python3 plugins/phasekit/scripts/token_report.py folder-one folder-two
```

## License

[MIT](LICENSE)
