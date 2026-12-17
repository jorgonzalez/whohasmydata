import tempfile
import unittest
from datetime import date
from pathlib import Path

from whmd import tracker
from whmd.tracker import Tracker, add_months


class AddMonthsTest(unittest.TestCase):
    def test_plain(self):
        self.assertEqual(add_months(date(2026, 12, 15), 1), date(2027, 1, 15))

    def test_clamps_to_month_end(self):
        self.assertEqual(add_months(date(2027, 1, 31), 1), date(2027, 2, 28))
        self.assertEqual(add_months(date(2028, 1, 31), 1), date(2028, 2, 29))

    def test_three_months_across_year(self):
        self.assertEqual(add_months(date(2026, 11, 30), 3), date(2027, 2, 28))


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.t = Tracker(Path(self.dir.name) / "private" / "requests.sqlite")

    def tearDown(self):
        self.t.close()
        self.dir.cleanup()

    def test_draft_send_and_deadline(self):
        r = self.t.create("lusha", "access", "e-mail privacy@lusha.com", "private/outbox/x.txt", date(2026, 12, 15))
        self.assertEqual(r.status, "drafted")
        self.assertIsNone(r.due_on)
        r = self.t.mark("lusha", "sent", date(2026, 12, 16))
        self.assertEqual(r.sent_on, date(2026, 12, 16))
        self.assertEqual(r.due_on, date(2027, 1, 16))
        self.assertFalse(r.overdue(date(2027, 1, 16)))
        self.assertTrue(r.overdue(date(2027, 1, 17)))
        self.assertEqual([x.broker_id for x in self.t.overdue(date(2027, 2, 1))], ["lusha"])

    def test_extension_moves_deadline_to_three_months(self):
        self.t.create("apollo", "access", "", None, date(2026, 12, 1))
        self.t.mark("apollo", "sent", date(2026, 12, 1))
        r = self.t.mark("apollo", "extended", date(2026, 12, 20), note="they asked for more time")
        self.assertEqual(r.due_on, date(2027, 3, 1))

    def test_finished_request_is_not_overdue(self):
        self.t.create("zoominfo", "access", "", None, date(2026, 1, 1))
        self.t.mark("zoominfo", "sent", date(2026, 1, 1))
        r = self.t.mark("zoominfo", "data_received", date(2026, 1, 20))
        self.assertFalse(r.overdue(date(2026, 6, 1)))

    def test_events_keep_history(self):
        self.t.create("kaspr", "access", "", None, date(2026, 12, 1))
        self.t.mark("kaspr", "sent", date(2026, 12, 2))
        self.t.mark("kaspr", "id_requested", date(2026, 12, 5), note="wants a passport copy")
        req = self.t.latest("kaspr")
        self.assertEqual([e[1] for e in self.t.events(req.id)], ["drafted", "sent", "id_requested"])
        self.assertEqual(self.t.events(req.id)[-1][2], "wants a passport copy")

    def test_no_second_open_request(self):
        self.t.create("lusha", "access", "", None, date(2026, 12, 1))
        with self.assertRaises(ValueError):
            self.t.create("lusha", "access", "", None, date(2026, 12, 2))
        # a different kind is fine
        self.t.create("lusha", "erasure", "", None, date(2026, 12, 2))

    def test_bad_input(self):
        with self.assertRaises(ValueError):
            self.t.create("lusha", "letter", "", None, date(2026, 12, 1))
        with self.assertRaises(KeyError):
            self.t.mark("nobody", "sent", date(2026, 12, 1))
        self.t.create("lusha", "access", "", None, date(2026, 12, 1))
        with self.assertRaises(ValueError):
            self.t.mark("lusha", "lost", date(2026, 12, 1))
        with self.assertRaises(ValueError):
            self.t.mark("lusha", "extended", date(2026, 12, 1))

    def test_default_db_is_in_private(self):
        self.assertEqual(tracker.DB.parent.name, "private")


if __name__ == "__main__":
    unittest.main()
