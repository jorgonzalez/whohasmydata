import base64
import email
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from whmd import gmail, letters, tracker


class ReflowTest(unittest.TestCase):
    def test_joins_paragraphs_keeps_lists_and_signature(self):
        body = ("Dear Sir or Madam,\n\nI am writing to\nexercise my right.\n\n- Name: Erika\n- E-mail: e@example.org\n\n"
                "1. First item\n   continues here.\n2. Second.\n\nKind regards,\nErika Mustermann\n")
        out = letters.reflow(body)
        self.assertIn("I am writing to exercise my right.", out)
        self.assertIn("- Name: Erika\n- E-mail: e@example.org", out)
        self.assertIn("1. First item continues here.\n2. Second.", out)
        self.assertTrue(out.endswith("Kind regards,\nErika Mustermann\n"))

    def test_read_draft(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.txt"
            p.write_text("From: a@example.org\nTo: b@example.org\nSubject: Hi - Érika\n\nBody\n", encoding="utf-8")
            headers, body = letters.read_draft(p)
            self.assertEqual(headers, {"From": "a@example.org", "To": "b@example.org", "Subject": "Hi - Érika"})
            self.assertEqual(body, "Body\n")


class MessageTest(unittest.TestCase):
    def test_utf8_message(self):
        raw = gmail.build_message("erika@example.org", "privacy@acme.example", "Auskunft - Érika Müller",
                                  "Grüße,\nÉrika")
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        self.assertEqual(msg["To"], "privacy@acme.example")
        self.assertEqual(str(msg["Subject"]), "Auskunft - Érika Müller")
        self.assertIn("Grüße", msg.get_content())

    def test_send_posts_raw_message(self):
        with mock.patch.object(gmail, "api_post", return_value={"id": "m1", "threadId": "t1"}) as post:
            result = gmail.send("a@example.org", "b@example.org", "S", "B", token="tok")
        self.assertEqual(result["threadId"], "t1")
        path, token, payload = post.call_args[0]
        self.assertEqual((path, token), ("messages/send", "tok"))
        self.assertIn(b"To: b@example.org", base64.urlsafe_b64decode(payload["raw"]))


class TrackerGmailTest(unittest.TestCase):
    def test_gmail_ids_and_migration(self):
        with tempfile.TemporaryDirectory() as d:
            db = Path(d) / "r.sqlite"
            import sqlite3
            old = sqlite3.connect(str(db))
            old.executescript(tracker.SCHEMA)  # a database from before the gmail columns
            old.close()
            t = tracker.Tracker(db)
            r = t.create("acme", "access", "", None, date(2026, 12, 16))
            t.set_gmail(r.id, "thread-1", "msg-1")
            self.assertEqual(t.gmail_ids(r.id), ("thread-1", "msg-1"))
            t.close()


if __name__ == "__main__":
    unittest.main()
