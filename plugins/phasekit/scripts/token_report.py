#!/usr/bin/env python3
"""Compare Claude Code tokens between project folders.

  python3 token_report.py folder-one folder-two

Reads the local transcripts of every session started in each folder, subagents
included. It changes nothing and sends nothing. The transcript format is internal
to Claude Code, so an update can break this.
"""
import json
import os
import sys
from pathlib import Path

# Price of each kind of token compared with one normal input token of the same model.
# From https://platform.claude.com/docs/en/about-claude/pricing (December 2026).
WEIGHTS = {"input": 1, "write_5m": 1.25, "write_1h": 2, "read": 0.1, "output": 5}
CHEAPER_READS = {"fable-5-1": 0.025, "fable-5-2": 0.025, "mythos-5-1": 0.025,
                 "mythos-5-2": 0.025, "opus-5-5": 0.05, "opus-5-6": 0.05,
                 "sonnet-5-5": 0.05, "sonnet-5-6": 0.05}


def weigh(tokens, model):
    read = next((w for name, w in CHEAPER_READS.items() if name in model), WEIGHTS["read"])
    return sum(tokens[k] * (read if k == "read" else WEIGHTS[k]) for k in WEIGHTS)


def read_file(path):
    """Return (folder, session name, model names, {message id: tokens})."""
    folder, name, models, messages = None, None, set(), {}
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            folder = folder or row.get("cwd")
            name = row.get("customTitle") or name
            message = row.get("message")
            usage = message.get("usage") if isinstance(message, dict) else None
            if not usage or not message.get("id"):
                continue
            write = usage.get("cache_creation_input_tokens") or 0
            hour = (usage.get("cache_creation") or {}).get("ephemeral_1h_input_tokens") or 0
            # One reply can span several lines, so the last one replaces the others.
            tokens = {
                "input": usage.get("input_tokens") or 0, "write_5m": write - hour,
                "write_1h": hour, "read": usage.get("cache_read_input_tokens") or 0,
                "output": usage.get("output_tokens") or 0}
            model = message.get("model") or ""
            messages[message["id"]] = {**tokens, "weighted": weigh(tokens, model)}
            if model and model != "<synthetic>":  # an error message, not a model
                models.add(model)
    return folder, name, models, messages


def projects_folder():
    return Path(os.environ.get("CLAUDE_CONFIG_DIR", Path.home() / ".claude")) / "projects"


def context_size_of(path):
    """Return (tokens in the chat now, time it was last used) for a transcript."""
    try:
        with open(path, "rb") as handle:
            handle.seek(0, os.SEEK_END)
            handle.seek(max(0, handle.tell() - 2_000_000))  # the end is enough
            lines = handle.read().decode("utf-8", errors="replace").splitlines()
        last_used = os.path.getmtime(path)
    except (OSError, TypeError):
        return 0, 0
    for line in reversed(lines):
        try:
            row = json.loads(line)
            if row.get("isSidechain"):
                continue
            usage = row["message"]["usage"]
            size = sum(usage.get(k) or 0 for k in (
                "input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens",
                "output_tokens"))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if size:
            return size, last_used
    return 0, last_used


def context_size(session_id):
    found = list(projects_folder().glob(f"*/{session_id}.jsonl")) if session_id else []
    return context_size_of(found[0]) if found else (0, 0)


def last_reply(session_id):
    """Return (message id, text) of the newest reply that has text, or None."""
    found = list(projects_folder().glob(f"*/{session_id}.jsonl")) if session_id else []
    if not found:
        return None
    newest, texts = None, {}
    for line in found[0].read_text(encoding="utf-8", errors="replace").splitlines():
        try:
            row = json.loads(line)
            if (row.get("type") != "assistant" or row.get("isSidechain")
                    or row.get("isApiErrorMessage")):  # such as a usage limit
                continue
            message = row["message"]
            words = [part["text"] for part in message["content"] if part.get("type") == "text"]
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if words:  # one reply can span several lines
            newest = message.get("id")
            texts[newest] = "\n".join([*texts.get(newest, "").splitlines(), *words]).strip()
    return (newest, texts[newest]) if newest else None


def collect(folder):
    projects = projects_folder()
    sessions, models, seen = [], set(), set()
    for main in sorted(projects.glob("*/*.jsonl"), key=lambda p: p.stat().st_mtime):
        cwd, name, used, messages = read_file(main)
        if not cwd or os.path.realpath(cwd) != folder:
            continue
        largest = max((sum(m[k] for k in WEIGHTS) - m["output"] for m in messages.values()), default=0)
        for extra in main.with_suffix("").rglob("*.jsonl"):
            _, _, more, sub = read_file(extra)
            messages.update(sub)
            used |= more
        messages = {k: v for k, v in messages.items() if k not in seen}
        seen |= set(messages)
        if messages:
            models |= used
            total = {k: sum(m[k] for m in messages.values()) for k in (*WEIGHTS, "weighted")}
            sessions.append((name or main.stem[:8], len(messages), largest, total))
    return sessions, models


def all_tokens(total):
    return sum(total[k] for k in WEIGHTS)


def report(folders):
    results, all_models = [], set()
    for arg in folders:
        folder = os.path.realpath(os.path.expanduser(arg))
        sessions, models = collect(folder)
        if not sessions:
            sys.exit(f"No Claude Code sessions found for {folder}")
        print(f"\n{arg}   model: {', '.join(sorted(models)) or 'unknown'}")
        print(f"  {'session':<42}{'replies':>8}{'largest context':>17}{'all tokens':>13}{'weighted':>12}")
        for name, count, largest, total in sessions:
            print(f"  {name[:40]:<42}{count:>8,}{largest:>17,}{all_tokens(total):>13,}{round(total['weighted']):>12,}")
        everything = {k: sum(s[3][k] for s in sessions) for k in (*WEIGHTS, "weighted")}
        print(f"  {'TOTAL':<42}{sum(s[1] for s in sessions):>8,}{'':>17}"
              f"{all_tokens(everything):>13,}{round(everything['weighted']):>12,}")
        results.append((arg, all_tokens(everything), everything["weighted"]))
        all_models |= models
    if len(results) == 2:
        (_, all_a, cost_a), (b, all_b, cost_b) = results
        print()
        for label, one, two in (("all tokens", all_a, all_b), ("weighted", cost_a, cost_b)):
            change = (two - one) / one * 100
            print(f"{b} used {abs(change):.0f}% {'more' if change > 0 else 'less'} ({label})")
        print("\n\"Weighted\" is the fairer number: it counts cached tokens as cheap and output as expensive.")
    if len(all_models) > 1:
        print("Warning: more than one model was used, so the comparison is only rough.")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    report(sys.argv[1:])
