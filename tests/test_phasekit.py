"""Runs the real script against a fake `claude` command. No tokens are used."""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/phasekit/scripts/phasekit.py"
GOOD = ("## Status\ndone\n## Done\nx\n## Decisions\nx\n"
        "## Files changed\nx\n## Open issues\nnone\n")

# Each `--bg` call plays the next step of steps.json:
# [states that `claude agents` reports in turn, report text to write or null]
FAKE = f"""#!{sys.executable}
import json, os, re, sys
from pathlib import Path
a = sys.argv[1:]
assert os.environ["CLAUDE_CODE_FORCE_SESSION_PERSISTENCE"] == "1"
with open("calls.jsonl", "a") as f: f.write(json.dumps(a) + "\\n")
box = Path("box.json")
if a[0] == "--bg":
    steps = json.loads(Path("steps.json").read_text())
    if not steps: sys.exit("no session for you")
    states, report = steps.pop(0)
    Path("steps.json").write_text(json.dumps(steps))
    n = json.loads(box.read_text())["n"] + 1 if box.exists() else 1
    full = a[a.index("--resume") + 1] if "--resume" in a else f"full-{{n}}"
    box.write_text(json.dumps({{"n": n, "states": states, "full": full}}))
    if report is not None:
        path = re.search(r"(?:[Ww]rite|Fix) `?(\\.phasekit/\\w+/[\\w-]+\\.md)", a[-1])[1]
        Path(path).write_text(report)
    if "Question from" in a[-1] and "SILENT" not in a[-1]:
        log = Path(os.environ["CLAUDE_CONFIG_DIR"], "projects/x", full + ".jsonl")
        log.parent.mkdir(parents=True, exist_ok=True)
        part = lambda t: json.dumps({{"type": "assistant", "message": {{"id": f"r{{n}}",
            "content": [{{"type": "text", "text": t}}]}}}}) + "\\n"
        with log.open("a") as f: f.write(part("In pay.py,") + part(f"answer {{n}}"))
    print(f"backgrounded \u00b7 abcdef{{n:02d}} \u00b7 name")
elif a[0] == "agents" and box.exists():
    b = json.loads(box.read_text())
    state = b["states"].pop(0) if len(b["states"]) > 1 else b["states"][0]
    box.write_text(json.dumps(b))
    state, _, status = state.partition("+")
    print(json.dumps([{{"id": "other", "state": "working"}}, {{"id": f"abcdef{{b['n']:02d}}",
        "sessionId": b["full"], "state": state, "status": status or "busy", "waitingFor": "permission prompt"}}]))
elif a[0] == "agents":
    print("[]")
"""


@unittest.skipIf(os.name == "nt", "the fake claude script needs a Unix shell")
class PhasekitTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name).resolve()
        fake = self.dir / "bin/claude"
        fake.parent.mkdir()
        fake.write_text(FAKE, encoding="utf-8")
        fake.chmod(0o755)
        self.root = self.dir / ".phasekit"
        self.env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.dir),
                    "CLAUDE_CONFIG_DIR": str(self.dir / "cfg"), "PYTHONIOENCODING": "utf-8",
                    "PHASEKIT_POLL_SECONDS": "0.01", "PHASEKIT_OPEN": "0",
                    "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}"}
        self.env.pop("PHASEKIT_SUB", None)
        self.env.pop("PHASEKIT_LIMIT", None)

    def steps(self, *steps):
        (self.dir / "steps.json").write_text(json.dumps(steps))

    def call(self, *args, ok=True, stdin="", cwd=None, **env):
        r = subprocess.run([sys.executable, SCRIPT, *args], cwd=cwd or self.dir, text=True,
                           input=stdin, capture_output=True, env={**self.env, **env}, timeout=20)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def opened(self):
        calls = [json.loads(line) for line in (self.dir / "calls.jsonl").read_text().splitlines()]
        return [c for c in calls if c[0] == "--bg"]

    def transcript(self, session_id, size, hours_ago=0):
        path = self.dir / "cfg/projects/x" / f"{session_id}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps({"cwd": str(self.dir), "message": {
            "id": f"m-{session_id}", "model": "claude-opus-5-6",
            "usage": {"input_tokens": size, "output_tokens": 0}}}) + "\n")
        then = time.time() - hours_ago * 3600
        os.utime(path, (then, then))
        return str(path)

    # sub sessions

    def test_same_name_continues_the_same_session(self):
        self.steps([["working", "done"], GOOD], [["done"], GOOD])
        self.assertIn("DONE: s1", self.call("run", "Shop - payments", "gateway"))
        self.assertIn("DONE: s1", self.call("run", "shop -  Payments", "refunds"))
        first, second = self.opened()
        self.assertEqual(first[1:3], ["--name", "Shop - payments"])
        self.assertEqual(second[1:3], ["--resume", "full-1"])
        self.assertIn("refunds", second[-1])
        settings = json.loads(first[first.index("--settings") + 1])
        self.assertEqual(settings["worktree"]["bgIsolation"], "none")

    def run_again_after(self, size, hours_ago, *options, **env):
        self.steps([["done"], GOOD], [["done"], GOOD])
        self.call("run", "Pay", "one")
        self.transcript("full-1", size, hours_ago)
        self.call("run", "Pay", "two", *options, **env)
        return self.opened()[1]

    def test_big_session_is_replaced_and_knows_the_last_report(self):
        call = self.run_again_after(310_000, 0)
        self.assertEqual(call[1:3], ["--name", "Pay"])
        self.assertIn(".phasekit/results/pay-previous.md", call[-1])
        names = sorted(p.name for p in (self.root / "results").iterdir())
        self.assertEqual(names, ["pay-previous.md", "pay.md"])

    def test_old_report_is_not_taken_for_the_new_session(self):
        self.steps([["done"], GOOD], [["failed"], None])
        self.call("run", "Pay", "one")
        self.assertIn("STOPPED", self.call("run", "Pay", "two", "--fresh"))

    def test_last_report_survives_a_failed_replacement(self):
        self.steps([["done"], GOOD])
        self.call("run", "Pay", "one")
        self.call("run", "Pay", "two", "--fresh", ok=False)
        self.steps([["done"], GOOD])
        self.call("run", "Pay", "two", "--fresh")
        self.assertIn("pay-previous.md", self.opened()[-1][-1])

    def test_report_is_named_after_the_session(self):
        self.steps(*[[["done"], GOOD]] * 4)
        for name in ("Shop - Payments", "Shop/payments", "../../Etc", "भुगतान"):
            self.call("run", name, "x")
        names = {p.name for p in (self.root / "results").iterdir()}
        self.assertEqual(len(names), 4)
        self.assertLessEqual({"shop-payments.md", "shop-payments-s2.md", "etc.md"}, names)

    def test_medium_session_is_kept_while_the_cache_is_warm(self):
        self.assertEqual(self.run_again_after(200_000, 0)[1], "--resume")

    def test_medium_session_is_replaced_when_the_cache_expired(self):
        self.assertEqual(self.run_again_after(200_000, 5)[1], "--name")

    def test_small_session_is_kept_for_days(self):
        self.assertEqual(self.run_again_after(140_000, 72)[1], "--resume")

    def test_keep_fresh_and_limit_setting(self):
        self.assertEqual(self.run_again_after(400_000, 72, "--keep")[1], "--resume")

    def test_fresh_option(self):
        self.assertEqual(self.run_again_after(1_000, 0, "--fresh")[1], "--name")

    def test_limit_setting(self):
        self.assertEqual(self.run_again_after(60_000, 0, PHASEKIT_LIMIT="50000")[1], "--name")

    def test_question_goes_to_the_owner_and_needs_no_report(self):
        self.steps([["done"], GOOD], [["working", "done"], None], [["done"], None])
        self.call("run", "Pay", "one", "--owns", "payments, refunds")
        out = self.call("ask", "pay", "-", stdin="Why $5?")
        self.assertIn('ANSWER from s1 "Pay":\n\nIn pay.py,\nanswer 2', out)
        self.assertEqual(self.opened()[1][1:3], ["--resume", "full-1"])
        self.assertIn("Why $5?", self.opened()[1][-1])
        self.assertTrue(all("tart from the files and facts" in c[-1] for c in self.opened()[:2]))
        self.assertEqual((self.root / "results/pay.md").read_text(), GOOD)
        self.assertIn("STOPPED", self.call("ask", "pay", "SILENT"))  # not the old answer
        self.assertIn("no sub session", self.call("ask", "nope", "x", ok=False))

    def test_wrong_state_does_not_wait_forever(self):
        self.steps([["working", "working+idle"], GOOD], [["blocked+idle"], None],
                   [["working+idle"], None], [["done"], GOOD])
        self.assertIn("DONE", self.call("run", "Pay", "one"))
        self.assertIn("answer 2", self.call("ask", "Pay", "Why?"))
        self.assertIn("DONE", self.call("run", "Pay", "two", PHASEKIT_IDLE_SECONDS="0"))

    def test_new_chat_learns_who_owns_what(self):
        self.path = None
        self.steps([["done"], GOOD], [["done"], GOOD])
        self.call("run", "Pay", "one", "--owns", "payments,  refunds")
        self.call("run", "Pay", "two", "--fresh")
        self.assertIn("Pay (owns: payments, refunds)", self.call("list"))
        note = self.hook("note")["hookSpecificOutput"]["additionalContext"]
        self.assertEqual(note.count("- Pay (owns: payments, refunds)"), 1)

    def test_only_one_sub_session_at_a_time(self):
        self.steps([["blocked"], None])
        self.assertIn("NEEDS USER", self.call("run", "Pay", "one"))
        self.assertIn("is still blocked", self.call("run", "Search", "two", ok=False))
        self.assertEqual(len(self.opened()), 1)

    def test_wait_after_prompt_does_not_repeat_the_same_prompt(self):
        self.steps([["blocked", "blocked", "blocked", "working", "done"], None])
        self.assertIn("NEEDS USER", self.call("run", "Pay", "one"))
        (self.root / "results/pay.md").write_text(GOOD)
        self.assertIn("DONE", self.call("wait", "pay", "--after-prompt"))

    def test_bad_report_is_sent_back_only_once(self):
        self.steps([["done"], None], [["done"], GOOD + "word " * 500])
        self.assertIn("BAD REPORT", self.call("run", "Pay", "one"))
        self.assertEqual(self.opened()[1][1:3], ["--resume", "full-1"])
        self.assertEqual(len(self.opened()), 2)

    def test_question_then_answer(self):
        self.steps([["done"], GOOD.replace("done", "blocked")], [["done"], GOOD])
        self.assertIn("BLOCKED", self.call("run", "Pay", "one"))
        self.assertIn("DONE", self.call("run", "s1", "yes"))
        self.assertEqual(self.opened()[1][1], "--resume")

    def test_crashed_session_is_reported(self):
        self.steps([["failed"], None])
        self.assertIn("STOPPED", self.call("run", "Pay", "one"))

    def test_failed_run_keeps_the_last_report(self):
        self.steps([["done"], GOOD])
        self.call("run", "Pay", "one")
        self.call("run", "Pay", "two", ok=False)
        self.assertEqual((self.root / "results/pay.md").read_text(), GOOD)

    def test_text_from_stdin_is_not_changed(self):
        self.steps([["done"], GOOD], [["done"], GOOD])
        text = 'price is $5, run `make`, use {braces}, say "hi"'
        self.call("run", "Pay", "-", stdin=text)
        self.call("run", "Pay", "-", stdin=text)
        self.assertTrue(all(text in call[-1] for call in self.opened()))

    def test_list_works_from_a_subfolder_and_shows_sizes(self):
        self.assertIn("No sub sessions", self.call("list"))
        self.steps([["done"], GOOD])
        self.call("run", "Pay", "one")
        self.transcript("full-1", 62_000)
        del self.env["CLAUDE_PROJECT_DIR"]
        (self.dir / "src").mkdir()
        self.assertIn("s1   done        62k  Pay", self.call("list", cwd=self.dir / "src"))

    def test_sessions_from_older_versions_still_work(self):
        self.root.mkdir()
        old = {"name": "Old", "id": "abc", "session_id": "full-id", "accept_edits": False}
        for data in ({"1": old}, [{**old, "ref": "s1", "feature": "F", "phase": 1,
                                   "report": ".phasekit/handoffs/01.md"}]):
            (self.root / "sessions.json").write_text(json.dumps(data))
            self.steps([["done"], GOOD])
            self.assertIn("DONE: s1", self.call("run", "Old", "more"))

    def test_open_prints_a_command_when_no_tab_is_possible(self):
        self.steps([["done"], GOOD])
        self.call("run", "Pay", "one")
        for name in ("TMUX", "TERM_PROGRAM", "WT_SESSION", "GNOME_TERMINAL_SCREEN"):
            self.env.pop(name, None)
        self.assertIn("claude attach abcdef01", self.call("open", "pay"))
        self.assertIn("no sub session", self.call("open", "nope", ok=False))

    def test_usage(self):
        self.transcript("a", 1000)
        self.transcript("b", 500)
        self.assertRegex(self.call("usage"), r"TOTAL\s+2\s+1,500\s+1,500")

    # hooks

    def hook(self, name, **env):
        event = {"session_id": "main", "transcript_path": self.path}
        out = self.call(name, stdin=json.dumps(event), **env)
        return json.loads(out) if out else None

    def test_hooks_are_silent_in_a_normal_project(self):
        self.path = self.transcript("main", 900_000)
        self.assertIsNone(self.hook("note"))
        self.assertIsNone(self.hook("size"))
        self.assertFalse(self.root.exists())

    def test_note_gives_a_new_chat_the_saved_progress(self):
        self.path = None
        self.root.mkdir()
        (self.root / "progress.md").write_text("## Next\nBuild refunds\n")
        note = self.hook("note")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("Build refunds", note)
        self.assertIsNone(self.hook("note", PHASEKIT_SUB="1"))

    def test_size_warning_goes_to_the_user_and_does_not_nag(self):
        self.root.mkdir()
        (self.root / "plan.md").write_text("# Shop\n")
        self.path = self.transcript("main", 250_000)
        self.assertIsNone(self.hook("size"))
        self.path = self.transcript("main", 310_000)
        self.assertIsNone(self.hook("size", PHASEKIT_SUB="1"))
        self.assertEqual(list(self.hook("size")), ["systemMessage"])
        self.assertIsNone(self.hook("size"))
        self.path = self.transcript("main", 365_000)
        self.assertIn("365k", self.hook("size")["systemMessage"])


if __name__ == "__main__":
    unittest.main()
