# phasekit

A Claude Code plugin for building large features while your main chat stays small.

Ask for a big feature as you normally would. Claude splits it into phases, and a worker does each phase in its own context. Only a short report comes back to your chat. Progress is saved in your project, so you can open a new chat days later and type "continue".

**Status: early version (0.1.0).** Token savings have not been measured yet.

## Install

You need Claude Code, and `python3` on your PATH for the hooks. In Claude Code:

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

To continue later, start a **new** chat in the same project and type `continue`. Resuming the old chat brings its whole history back.

## How it works

| Part | Job |
|---|---|
| `phases` skill | Tells Claude how to split and run a large feature |
| `phase-worker` agent | Does one phase in its own context |
| `SessionStart` hook | Tells a new chat which phase is next |
| `SubagentStop` hook | Sends the worker back once if its handoff is missing, malformed or over 400 words, then ticks the phase |

Everything is stored as text in your project. There is no server or database.

```text
.phasekit/
  plan.md          goal, rules, phases and decisions
  handoffs/01.md   short summary of each phase
  usage.jsonl      size of each worker's context
```

Commit this folder to share progress with your team, or add it to `.gitignore`.

## Limits

- Workers use tokens too. The benefit is that their file reads and test output are not sent again with every later message in your main chat. For small tasks this costs more than it saves.
- Claude decides when to use the skill, so it can miss a large task.
- The hook checks a handoff's shape and length, not whether it is correct. Review the code.
- `usage.jsonl` is read from Claude Code's internal transcripts, so an update can break it. Nothing else depends on it.

## Develop

```bash
claude --plugin-dir ./plugins/phasekit   # try local changes
python3 -m unittest discover tests       # test the hooks
claude plugin validate .
```
