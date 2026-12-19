import plistlib
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from whmd import run
from whmd.gmail import GmailError
from whmd.tracker import Tracker


class CheckTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.t = Tracker(Path(self.dir.name) / "private" / "requests.sqlite")
        for broker, sent in (("acme", date(2026, 11, 1)), ("globex", date(2026, 12, 1)),
                             ("initech", date(2026, 12, 20)), ("umbrella", date(2026, 10, 1))):
            self.t.create(broker, "access", "email", None, sent)
            self.t.mark(broker, "sent", sent)
        self.t.mark("umbrella", "data_received", date(2026, 10, 20))  # finished: never overdue

    def tearDown(self):
        self.t.close()
        self.dir.cleanup()

    def test_deadlines(self):
        report = run.check(self.t, date(2026, 12, 30), lambda: [])
        self.assertEqual(report.overdue, ["acme access (due 2026-12-01)"])
        self.assertEqual(report.soon, ["globex access (due 2027-01-01)"])
        self.assertIsNone(report.problem)
        self.assertEqual(report.notification(), "overdue: acme; due soon: globex")

    def test_new_replies(self):
        replies = [SimpleNamespace(broker_id="globex", marked="acknowledged", category="acknowledged"),
                   SimpleNamespace(broker_id="globex", marked=None, category="other")]
        report = run.check(self.t, date(2026, 11, 20), lambda: replies)
        self.assertEqual(report.new, ["globex: marked acknowledged", "globex: other, read it"])
        self.assertEqual(report.notification(), "2 new replies (globex)")

    def test_expired_gmail_still_checks_deadlines(self):
        def collect():
            raise GmailError("Gmail access has expired or was revoked")
        report = run.check(self.t, date(2026, 12, 30), collect)
        self.assertIn("acme access (due 2026-12-01)", report.overdue)
        self.assertIn("python3 -m whmd gmail connect", report.notification())

    def test_no_network(self):
        def collect():
            raise OSError("no route to host")
        report = run.check(self.t, date(2026, 11, 20), collect)
        self.assertEqual(report.notification(), "Gmail check failed, see private/run.log")

    def test_quiet_day(self):
        report = run.check(self.t, date(2026, 11, 20), lambda: [])
        self.assertIsNone(report.notification())
        self.assertEqual(report.lines(), ["Nothing new; no deadline in the next few days."])


class NotifyTest(unittest.TestCase):
    def test_text_is_an_argument_not_script(self):
        calls = []
        text = 'x" & do shell script "touch /tmp/pwned'
        self.assertTrue(run.notify(text, runner=lambda argv, **kw: calls.append(argv), platform="darwin"))
        argv = calls[0]
        self.assertEqual(argv[0], "osascript")
        self.assertEqual(argv[-2:], [text, run.TITLE])
        self.assertFalse(any(text in a for a in argv[:-2]))

    def test_not_on_other_systems(self):
        self.assertFalse(run.notify("hi", runner=lambda *a, **k: self.fail("ran"), platform="linux"))


class PlistTest(unittest.TestCase):
    def test_valid_daily_job(self):
        root = Path("/Users/example/code/who & has")
        data = plistlib.loads(run.plist(root, "/usr/bin/python3", 9, 5).encode())
        self.assertEqual(data["Label"], run.LABEL)
        self.assertEqual(data["ProgramArguments"], ["/usr/bin/python3", "-m", "whmd", "run", "--notify"])
        self.assertEqual(data["WorkingDirectory"], str(root))
        self.assertEqual(data["StartCalendarInterval"], {"Hour": 9, "Minute": 5})
        self.assertEqual(data["StandardOutPath"], str(root / "private" / "run.log"))


if __name__ == "__main__":
    unittest.main()


class DisputedReplyTest(unittest.TestCase):
    def test_report_names_both_readings(self):
        with tempfile.TemporaryDirectory() as d:
            t = Tracker(Path(d) / "r.sqlite")
            reply = SimpleNamespace(broker_id="acme", marked=None, category="acknowledged",
                                    llm_category="no_data", disputed=True)
            report = run.check(t, date(2026, 12, 2), lambda: [reply])
            t.close()
        self.assertEqual(report.new, ["acme: rules say acknowledged, model says no_data, read it"])
        self.assertEqual(report.notification(), "1 new reply (acme)")
