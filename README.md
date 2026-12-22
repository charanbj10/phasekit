# phasekit

A Claude Code plugin for **very large projects**: work that lasts days or weeks and does not fit in one chat.

It saves where you are, so a fresh chat can continue without explanations. For big separate parts of a project, it also gives you named sub sessions that you can reopen and reuse.

**Status: early version (0.4.1).** Savings on very large projects are not proven yet.

## When not to use it

For small and medium features, use normal Claude Code. We built the same finance app both ways with Opus 5.6, using phasekit 0.3:

| | Tokens (weighted by price) | Result |
|---|---|---|
| Normal chat | 275k | Complete, all tests pass |
| phasekit 0.3 | 1,000k | Complete, similar quality |

Every new session has a starting cost, so splitting medium work wastes tokens. This is one run on one app. Since 0.4, phasekit is told to leave questions, fixes, and small and medium features to your normal chat.

## Install

You need a recent Claude Code with background sessions (`claude --bg`), and `python3` on your PATH. In Claude Code:

```text
/plugin marketplace add charanbj10/phasekit
/plugin install phasekit@phasekit
```

Start a new session afterwards.

## Use

**Work in your normal chat.** For a very large project, Claude agrees a plan with you and saves it in `.phasekit/plan.md`.

**When the chat gets big,** phasekit shows a short warning. At a good stopping point:

```text
You:  save progress
You:  /clear
You:  continue
```

The new chat starts small and already knows where you stopped. The same works after a night or a week.

**For a big separate part of the project,** ask for a sub session:

```text
Create a sub session for payments and add refunds
Ask the payments session to support partial refunds
Show my sub sessions
Open the payments session
How many tokens has this project used?
```

Each one is a real Claude Code session with its own name, such as `Shop - payments`, so it also appears in `claude -r`. It opens in a new tab in tmux, iTerm2, Windows Terminal and GNOME Terminal, and in a new window in macOS Terminal. In other terminals, Claude gives you the command.

If a sub session needs a permission, your main chat tells you. Claude never approves it for you.

## How it saves tokens

- **Fresh chats.** Every message sends the whole chat again, so a small chat is cheaper than a huge one.
- **Reuse.** The same name continues the same sub session, so you do not pay the starting cost again.
- **Replace when needed.** A sub session is replaced when it reaches 150k tokens, or 75k if it was not used for an hour, because continuing it would mean caching the whole chat again. The new one reads the last report.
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
| `PHASEKIT_LIMIT` | `150000` | Tokens before a chat counts as big |
| `PHASEKIT_OPEN` | on | Set to `0` to stop opening terminal tabs |

## Limits

- Claude decides when a project is large enough, so it can be wrong. Say "use phasekit" or "do not use phasekit" to decide yourself.
- A plugin cannot clear your chat, so you type `/clear`.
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
