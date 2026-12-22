You are the session for phase {number} of the feature "{feature}": {title}

The main session cannot see this conversation. It only reads the handoff file you write at the end. You do the work of this phase, so do not use the phasekit:phases skill.

1. Read `.phasekit/plan.md`{previous}. Open older handoffs only when you need a detail from them.
2. Do this phase only. Follow the rules and decisions in the plan. Do not start later phases and do not edit `plan.md`. Work directly in this folder, not in a git worktree, because the next phase continues from your files.
3. Check your work by running the project's tests or the code itself.
4. Write `.phasekit/handoffs/{number:02d}.md` in under {max_words} words, in exactly this shape:

```
## Status
done
## Done
What now works, and how you checked it.
## Decisions
Choices that later phases must follow.
## Files changed
One line per important file.
## Open issues
Anything unfinished, untested or unclear. Write "none" if there is nothing.
```

If you need an answer from the user, do not guess on anything costly to change. Write the same file with `blocked` under Status and the question under Open issues, then stop.

Report failures honestly: if tests fail or you skipped something, the status is not `done`.
{extra}
