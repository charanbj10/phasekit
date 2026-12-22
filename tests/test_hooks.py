"""Runs the hook script the way Claude Code does: JSON on stdin."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HOOK = Path(__file__).resolve().parents[1] / "plugins/phasekit/hooks/phasekit.py"
PLAN = "# Billing\n\n## Phases\n- [x] 1. Models\n- [~] 2. API\n- [ ] 3. UI\n"
GOOD = ("## Status\ndone\n## Done\nx\n## Decisions\nx\n"
        "## Files changed\nx\n## Open issues\nnone\n")


class HookTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name)
        self.root = self.project / ".phasekit"
        (self.root / "handoffs").mkdir(parents=True)
        self.plan = self.root / "plan.md"
        self.plan.write_text(PLAN)

    def hook(self, name, **event):
        result = subprocess.run(
            [sys.executable, HOOK], capture_output=True, text=True,
            input=json.dumps({"hook_event_name": name, **event}),
            env={**os.environ, "CLAUDE_PROJECT_DIR": str(self.project)})
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout) if result.stdout else None

    def handoff(self, text):
        (self.root / "handoffs/02.md").write_text(text)

    def test_start_note_shows_progress(self):
        note = self.hook("SessionStart")["hookSpecificOutput"]["additionalContext"]
        self.assertIn("2. API (in progress)", note)

    def test_start_is_silent_without_unfinished_work(self):
        self.plan.write_text(PLAN.replace("[~]", "[x]").replace("[ ]", "[x]"))
        self.assertIsNone(self.hook("SessionStart"))
        self.plan.unlink()
        self.assertIsNone(self.hook("SessionStart"))

    def test_missing_handoff_blocks_once(self):
        self.assertEqual(self.hook("SubagentStop")["decision"], "block")
        self.assertIsNone(self.hook("SubagentStop", stop_hook_active=True))
        self.assertIn("[~] 2.", self.plan.read_text())

    def test_bad_handoffs_block(self):
        for text, reason in [("## Status\ndone\n", "missing heading"),
                             (GOOD + "word " * 500, "limit is 400"),
                             (GOOD.replace("done", "mostly"), "must be only")]:
            self.handoff(text)
            self.assertIn(reason, self.hook("SubagentStop")["reason"])

    def test_good_handoff_ticks_only_its_phase(self):
        self.handoff(GOOD)
        self.assertIsNone(self.hook("SubagentStop"))
        self.assertEqual(self.plan.read_text(), PLAN.replace("[~]", "[x]"))

    def test_blocked_phase_stays_open(self):
        self.handoff(GOOD.replace("done", "blocked"))
        self.assertIsNone(self.hook("SubagentStop"))
        self.assertEqual(self.plan.read_text(), PLAN)

    def test_usage_counts_each_message_once(self):
        def line(i, n):
            return json.dumps({"message": {"id": i, "usage": {
                "input_tokens": n, "cache_read_input_tokens": 100}}})
        log = self.project / "agent.jsonl"
        log.write_text("\n".join([line("a", 10), line("a", 10), "bad", line("b", 50)]))
        self.handoff(GOOD)
        self.hook("SubagentStop", agent_transcript_path=str(log))
        self.assertEqual(json.loads((self.root / "usage.jsonl").read_text()), {
            "phase": 2, "status": "done", "requests": 2,
            "largest_context_tokens": 150, "input_tokens_processed": 260})


if __name__ == "__main__":
    unittest.main()
