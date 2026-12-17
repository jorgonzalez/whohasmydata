import email
import tempfile
import unittest
from datetime import date
from email import policy
from pathlib import Path

from whmd import gmail, registry, reply, tracker

ACME = registry.Broker(id="acme", name="Acme", priority=1, privacy_email="privacy@acme.example")


def headers(**h):
    return {"payload": {"headers": [{"name": k.replace("_", "-"), "value": v} for k, v in h.items()]}}


class TargetTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.t = tracker.Tracker(Path(self.dir.name) / "r.sqlite")
        self.req = self.t.create("acme", "access", "e-mail", None, date(2026, 12, 16))
        self.t.mark("acme", "sent", date(2026, 12, 16))
        self.t.set_gmail(self.req.id, "T1", "M0")
        self.msgs = {
            "M0": headers(From="me@example.org", To="privacy@acme.example", Subject="Access request",
                          Message_ID="<m0@example.org>"),
            "M1": headers(From="Bot <noreply@acme.example>", Reply_To="Privacy <privacy@acme.example>",
                          Subject="Re: Access request", Message_ID="<m1@acme.example>", References="<m0@example.org>"),
            "M2": headers(From="someone@evil.example", Subject="Re: Access request", Message_ID="<m2@evil.example>"),
        }

    def tearDown(self):
        self.t.close()
        self.dir.cleanup()

    def api(self, path, token, params=None):
        return self.msgs[path.split("/")[1]]

    def test_reminder_goes_to_our_letters_address(self):
        to = reply.target(self.t, self.t.latest("acme"), ACME, "tok", self.api)
        self.assertEqual((to.to, to.subject, to.thread_id, to.in_reply_to), (
            "privacy@acme.example", "Re: Access request", "T1", "<m0@example.org>"))

    def test_answers_their_latest_message_via_reply_to(self):
        self.t.add_message("M1", self.req.id, date(2026, 12, 17), "Bot", "Re: Access request", "acknowledged", "x")
        to = reply.target(self.t, self.t.latest("acme"), ACME, "tok", self.api)
        self.assertEqual(to.to, "privacy@acme.example")
        self.assertEqual(to.subject, "Re: Access request")  # no "Re: Re:"
        self.assertEqual((to.in_reply_to, to.references), ("<m1@acme.example>", "<m0@example.org>"))

    def test_refuses_recipient_outside_company_domains(self):
        self.t.add_message("M2", self.req.id, date(2026, 12, 18), "x", "Re", "other", "x")
        with self.assertRaises(ValueError):
            reply.target(self.t, self.t.latest("acme"), ACME, "tok", self.api)

    def test_needs_a_thread(self):
        self.t.create("other", "access", "e-mail", None, date(2026, 12, 16))
        self.t.mark("other", "sent", date(2026, 12, 16))
        with self.assertRaises(ValueError):
            reply.target(self.t, self.t.latest("other"), registry.Broker(id="other", name="O", priority=1,
                         privacy_email="p@o.example"), "tok", self.api)


class ThreadedMessageTest(unittest.TestCase):
    def test_reply_headers(self):
        raw = gmail.build_message("me@example.org", "privacy@acme.example", "Re: Access", "Hello",
                                  in_reply_to="<m1@acme.example>", references="<m0@example.org>")
        msg = email.message_from_bytes(raw, policy=policy.default)
        self.assertEqual(msg["In-Reply-To"], "<m1@acme.example>")
        self.assertEqual(msg["References"], "<m0@example.org> <m1@acme.example>")

    def test_thread_id_in_payload(self):
        from unittest import mock
        with mock.patch.object(gmail, "api_post", return_value={"id": "m", "threadId": "T1"}) as post:
            gmail.send("a@example.org", "b@example.org", "S", "B", token="tok", thread_id="T1",
                       in_reply_to="<x@y>")
        self.assertEqual(post.call_args[0][2]["threadId"], "T1")


if __name__ == "__main__":
    unittest.main()
