"""Runs the real script against a fake `claude` command. No tokens are used."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "plugins/phasekit/scripts/phasekit.py"
PLAN = "# Billing\n\n## Phases\n- [ ] 1. Models\n- [ ] 2. API\n"
GOOD = ("## Status\ndone\n## Done\nx\n## Decisions\nx\n"
        "## Files changed\nx\n## Open issues\nnone\n")

# Each `--bg` call plays the next step of steps.json:
# [states that `claude agents` reports in turn, handoff text to write or null]
FAKE = f"""#!{sys.executable}
import json, re, sys
from pathlib import Path
import os
a = sys.argv[1:]
assert os.environ["CLAUDE_CODE_FORCE_SESSION_PERSISTENCE"] == "1"
with open("calls.jsonl", "a") as f: f.write(json.dumps(a) + "\\n")
box = Path("box.json")
if a[0] == "--bg":
    steps = json.loads(Path("steps.json").read_text())
    if not steps: sys.exit("no session for you")
    states, handoff = steps.pop(0)
    Path("steps.json").write_text(json.dumps(steps))
    n = json.loads(box.read_text())["n"] + 1 if box.exists() else 1
    box.write_text(json.dumps({{"n": n, "states": states}}))
    if handoff is not None:
        report = re.search(r"(?:[Ww]rite|Fix) `?(\\.phasekit/\\w+/\\w+\\.md)", a[-1])[1]
        Path(report).write_text(handoff)
    print(f"backgrounded \u00b7 abcdef{{n:02d}} \u00b7 name")
elif a[0] == "agents":
    b = json.loads(box.read_text())
    state = b["states"].pop(0) if len(b["states"]) > 1 else b["states"][0]
    box.write_text(json.dumps(b))
    print(json.dumps([{{"id": "other", "state": "working"}},
        {{"id": f"abcdef{{b['n']:02d}}", "sessionId": "full-id", "state": state, "waitingFor": "permission prompt"}}]))
"""


@unittest.skipIf(os.name == "nt", "the fake claude script needs a Unix shell")
class PhasekitTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        fake = self.dir / "bin/claude"
        fake.parent.mkdir()
        fake.write_text(FAKE, encoding="utf-8")
        fake.chmod(0o755)
        self.env = {**os.environ, "CLAUDE_PROJECT_DIR": str(self.dir),
                    "PHASEKIT_POLL_SECONDS": "0.01", "PHASEKIT_OPEN": "0", "PYTHONIOENCODING": "utf-8",
                    "PATH": f"{fake.parent}{os.pathsep}{os.environ['PATH']}"}
        self.plan = self.dir / ".phasekit/plan.md"
        self.plan.parent.mkdir()
        self.plan.write_text(PLAN)

    def steps(self, *steps):
        (self.dir / "steps.json").write_text(json.dumps(steps))

    def run_it(self, *args, ok=True, stdin="", cwd=None):
        r = subprocess.run([sys.executable, SCRIPT, *args], cwd=cwd or self.dir, text=True,
                           input=stdin, capture_output=True, env=self.env, timeout=20)
        self.assertEqual(r.returncode == 0, ok, r.stdout + r.stderr)
        return r.stdout + r.stderr

    def opened(self):
        calls = [json.loads(l) for l in (self.dir / "calls.jsonl").read_text().splitlines()]
        return [c for c in calls if c[0] == "--bg"]

    def test_two_phases_get_two_named_sessions(self):
        self.steps([["working", "working", "done"], GOOD], [["done"], GOOD])
        self.assertIn("Billing - phase 1 - Models", self.run_it("start", "1"))
        self.assertIn("[~] 1.", self.plan.read_text())
        self.assertIn("DONE:", self.run_it("wait", "1"))
        self.assertIn("[x] 1.", self.plan.read_text())
        self.run_it("start", "2", "--accept-edits", "--note", "use REST")
        first, second = self.opened()
        self.assertEqual(second[1:3], ["--name", "Billing - phase 2 - API"])
        self.assertIn("handoffs/01.md", second[-1])
        self.assertIn("use REST", second[-1])
        self.assertIn("acceptEdits", second)
        self.assertNotIn("acceptEdits", first)
        self.assertIn('"bgIsolation": "none"', first[first.index("--settings") + 1])

    def test_bad_handoff_is_sent_back_to_the_same_session(self):
        self.steps([["done"], "## Status\ndone\n"], [["done"], GOOD])
        self.run_it("start", "1")
        self.assertIn("DONE:", self.run_it("wait", "1"))
        fix = self.opened()[1]
        self.assertEqual(fix[1:3], ["--resume", "full-id"])
        self.assertIn("missing heading", fix[-1])

    def test_bad_handoff_is_sent_back_only_once(self):
        self.steps([["done"], None], [["done"], GOOD + "word " * 500])
        self.run_it("start", "1")
        self.assertIn("BAD REPORT", self.run_it("wait", "1"))
        self.assertEqual(len(self.opened()), 2)
        self.assertIn("[~] 1.", self.plan.read_text())

    def test_permission_prompt_goes_to_the_user(self):
        self.steps([["blocked"], None])
        self.run_it("start", "1")
        out = self.run_it("wait", "1")
        self.assertIn("NEEDS USER", out)
        self.assertIn("claude attach abcdef01", out)
        self.assertEqual(len(self.opened()), 1)

    def test_wait_after_prompt_does_not_report_the_same_prompt(self):
        self.steps([["blocked", "blocked", "working", "done"], GOOD])
        self.run_it("start", "1")
        self.assertIn("DONE:", self.run_it("wait", "1", "--after-prompt"))

    def test_question_then_answer_uses_the_same_session(self):
        self.steps([["done"], GOOD.replace("done", "blocked")], [["done"], GOOD])
        self.run_it("start", "1")
        self.assertIn("BLOCKED", self.run_it("wait", "1"))
        self.assertIn("[~] 1.", self.plan.read_text())
        self.run_it("send", "1", "yes, partial refunds")
        self.assertIn("DONE:", self.run_it("wait", "1"))
        self.assertEqual(self.opened()[1][1:3], ["--resume", "full-id"])

    def test_crashed_session_is_reported(self):
        self.steps([["failed"], None])
        self.run_it("start", "1")
        self.assertIn("STOPPED", self.run_it("wait", "1"))

    def test_order_and_double_start(self):
        self.steps([["working"], None])
        self.assertIn("phase 1 is not done", self.run_it("start", "2", ok=False))
        self.run_it("start", "1")
        self.assertIn("in progress", self.run_it("start", "1", ok=False))

    def test_task_session_without_a_plan(self):
        self.plan.unlink()
        self.steps([["done"], GOOD])
        self.assertIn("Started s1: Write docs", self.run_it("new", "Write docs", "Document the API"))
        self.assertIn("DONE: s1", self.run_it("wait", "s1"))
        self.assertIn("Document the API", self.opened()[0][-1])

    def test_list_and_reuse_after_the_feature_is_archived(self):
        self.steps([["done"], GOOD], [["done"], GOOD], [["done"], GOOD])
        self.run_it("start", "1")
        self.run_it("wait", "1")
        self.plan.write_text(PLAN.replace("Billing", "Search"))
        self.run_it("start", "1")
        out = self.run_it("list")
        self.assertIn("s1   closed   Billing - phase 1 - Models", out)
        self.assertIn("s2   done     Search - phase 1 - Models", out)
        self.run_it("wait", "1")
        self.run_it("send", "s1", "add refunds")
        self.assertIn("DONE: s1", self.run_it("wait", "s1"))
        self.assertTrue((self.dir / ".phasekit/results/s1.md").exists())
        self.assertIn("[x] 1.", self.plan.read_text())

    def test_reads_the_list_from_version_0_2(self):
        self.steps([["done"], GOOD])
        (self.dir / ".phasekit/sessions.json").write_text(json.dumps({"1": {
            "name": "Old", "id": "abc", "session_id": "full-id", "accept_edits": False}}))
        self.run_it("send", "1", "more")
        self.assertIn("DONE: s1", self.run_it("wait", "1"))

    def test_open_prints_a_command_when_no_tab_is_possible(self):
        self.steps([["done"], GOOD])
        self.run_it("start", "1")
        for name in ("TMUX", "TERM_PROGRAM", "WT_SESSION", "GNOME_TERMINAL_SCREEN"):
            self.env.pop(name, None)
        self.assertIn("claude attach abcdef01", self.run_it("open", "1"))

    def test_failed_send_keeps_the_last_report(self):
        self.steps([["done"], GOOD])
        self.run_it("start", "1")
        self.run_it("wait", "1")
        self.run_it("send", "1", "more", ok=False)
        self.assertEqual((self.dir / ".phasekit/handoffs/01.md").read_text(), GOOD)
        self.assertIn("[x] 1.", self.plan.read_text())

    def test_old_session_does_not_touch_a_new_feature_with_the_same_name(self):
        self.steps(*[[["done"], GOOD]] * 3)
        for _ in range(2):
            self.plan.write_text(PLAN)
            self.run_it("start", "1")
            self.run_it("wait", "1")
        self.run_it("send", "s1", "old work")
        self.assertIn("[x] 1.", self.plan.read_text())
        self.assertTrue((self.dir / ".phasekit/handoffs/01.md").exists())
        self.assertTrue((self.dir / ".phasekit/results/s1.md").exists())

    def test_works_from_a_subfolder(self):
        self.steps([["done"], GOOD])
        self.run_it("start", "1")
        del self.env["CLAUDE_PROJECT_DIR"]
        (self.dir / "src").mkdir()
        self.assertIn("s1", self.run_it("list", cwd=self.dir / "src"))

    def test_text_from_stdin_is_not_changed(self):
        self.steps([["done"], GOOD], [["done"], GOOD])
        text = 'price is $5, run `make`, say "hi"'
        self.run_it("new", "Docs", "-", stdin=text)
        self.run_it("send", "s1", "-", stdin=text)
        self.assertTrue(all(text in call[-1] for call in self.opened()))

    def test_unknown_session(self):
        self.assertIn("no sub session", self.run_it("send", "s9", "x", ok=False))

    def test_note_for_a_new_chat(self):
        note = json.loads(self.run_it("note"))["hookSpecificOutput"]["additionalContext"]
        self.assertIn("2. API (todo)", note)
        self.plan.write_text(PLAN.replace("[ ]", "[x]"))
        self.assertEqual(self.run_it("note"), "")
        self.plan.unlink()
        self.assertEqual(self.run_it("note"), "")


if __name__ == "__main__":
    unittest.main()
