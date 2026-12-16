import base64
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from whm import inbox, registry, tracker

ACME = registry.Broker(id="acme", name="Acme", priority=1, privacy_email="privacy@acme.example")


def b64(s):
    return base64.urlsafe_b64encode(s.encode()).decode()


class ScopeTest(unittest.TestCase):
    def test_query_always_has_sender_filter(self):
        q = inbox.search_query(["acme.example", "acme-help.example"], date(2026, 12, 16))
        self.assertEqual(q, "(from:acme.example OR from:acme-help.example) after:2026/12/15")

    def test_no_domains_refused(self):
        with self.assertRaises(ValueError):
            inbox.search_query([], date(2026, 12, 16))

    def test_from_company(self):
        d = ["acme.example"]
        self.assertTrue(inbox.from_company("Privacy <privacy@acme.example>", d))
        self.assertTrue(inbox.from_company("bot@support.acme.example", d))
        self.assertFalse(inbox.from_company("x@notacme.example", d))
        self.assertFalse(inbox.from_company("acme.example@evil.example", d))

    def test_domains_default_to_privacy_email(self):
        self.assertEqual(ACME.domains, ["acme.example"])
        self.assertEqual(registry.Broker(id="f", name="F", priority=1, web_form="https://f.example/x").domains, [])


class ClassifyTest(unittest.TestCase):
    def test_categories(self):
        c = inbox.classify
        self.assertEqual(c("Thank you, we have received your request.", False), "acknowledged")
        self.assertEqual(c("To proceed we need to verify your identity.", False), "id_requested")
        self.assertEqual(c("We do not hold any personal data about you.", False), "no_data")
        self.assertEqual(c("We need to extend the deadline by a further two months.", False), "extended")
        self.assertEqual(c("Please find attached a copy of your data.", True), "data_received")
        self.assertEqual(c("We have received your request; report attached.", True), "data_received")
        self.assertEqual(c("Hello", False), "other")


class CollectTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.t = tracker.Tracker(Path(self.dir.name) / "r.sqlite")
        r = self.t.create("acme", "access", "e-mail", None, date(2026, 12, 16))
        self.t.mark("acme", "sent", date(2026, 12, 16))
        self.t.set_gmail(r.id, "T1", "M0")
        self.calls = []

    def tearDown(self):
        self.t.close()
        self.dir.cleanup()

    def fake_api(self, path, token, params=None):
        self.calls.append((path, params))
        msgs = {
            "M0": ("me@example.org", "T1", "Access request", "my letter"),
            "M1": ("Privacy <privacy@acme.example>", "T1", "Re: Access request", "We have received your request."),
            "M2": ("Newsletter <news@other.example>", "T9", "Sale!", "private stuff"),
        }
        if path == "profile":
            return {"emailAddress": "me@example.org"}
        if path == "settings/sendAs":
            return {"sendAs": [{"sendAsEmail": "me@example.org", "isPrimary": True}]}
        if path == "threads/T1":
            return {"messages": [{"id": "M0"}, {"id": "M1"}]}
        if path == "messages":
            return {"messages": [{"id": "M1"}, {"id": "M2"}]}  # a loose search match: M2
        gid = path.split("/")[1]
        sender, thread, subject, text = msgs[gid]
        headers = [{"name": "From", "value": sender}, {"name": "Subject", "value": subject},
                   {"name": "Date", "value": "Wed, 16 Dec 2026 09:29:00 +0100"}]
        return {"id": gid, "threadId": thread,
                "payload": {"headers": headers, "mimeType": "text/plain", "body": {"data": b64(text)}}}

    def test_collects_only_company_mail_and_marks_ack(self):
        with mock.patch.object(registry, "get", return_value=ACME):
            replies = inbox.collect(self.t, "tok", date(2026, 12, 16), api_get=self.fake_api,
                                    responses=Path(self.dir.name) / "responses")
        self.assertEqual([r.gmail_id for r in replies], ["M1"])
        self.assertEqual(replies[0].marked, "acknowledged")
        self.assertEqual(self.t.latest("acme").status, "acknowledged")
        # every search is filtered by sender; nothing but headers was asked of M2 and of our own M0
        for path, params in self.calls:
            if path == "messages":
                self.assertIn("from:acme.example", params["q"])
        full = [p for p, params in self.calls if params and params.get("format") == "full"]
        self.assertEqual(full, ["messages/M1"])
        saved = (replies[0].folder / "message.txt").read_text()
        self.assertIn("We have received your request.", saved)
        self.assertEqual(oct(replies[0].folder.stat().st_mode & 0o777), "0o700")
        # second run: nothing new
        with mock.patch.object(registry, "get", return_value=ACME):
            again = inbox.collect(self.t, "tok", date(2026, 12, 17), api_get=self.fake_api,
                                  responses=Path(self.dir.name) / "responses")
        self.assertEqual(again, [])

    def test_safe_name(self):
        self.assertEqual(inbox.safe_name("../../etc/pass wd?.pdf"), "pass wd_.pdf")
        self.assertEqual(inbox.safe_name(".."), "attachment")


if __name__ == "__main__":
    unittest.main()
