import base64
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from whmd import inbox, registry, tracker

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


LETTER = """Subject: Data subject access request

Dear Sir or Madam,

The identifiers above are given to you only so that you can answer this request. Please do not
ask for more proof of identity than you need to locate my data (Art. 12(6) GDPR).
Please answer within one month of receiving this request (Art. 12(3) GDPR).
"""


class TheirWordsTest(unittest.TestCase):
    def test_quoted_letter_is_not_read_as_theirs(self):
        c = inbox.classify
        reply = "Thanks, we will look into it.\n\nOn Wed, 16 Dec 2026, Erika <e@example.org> wrote:\n> " + \
                LETTER.replace("\n", "\n> ")
        self.assertEqual(c(reply, False, LETTER), "other")
        # quoted without ">" (some ticket systems paste the letter back in)
        self.assertEqual(c("We have received your request.\n\n" + LETTER, False, LETTER), "acknowledged")
        # the bare letter, with nothing of theirs
        self.assertEqual(c(LETTER, False, LETTER), "other")
        # German and Outlook-style quote headers
        self.assertEqual(c("Danke.\n\nAm 16.12.2026 um 09:00 schrieb Erika <e@example.org>:\n" + LETTER, False), "other")
        self.assertEqual(c("Noted.\n\nFrom: Erika\nSent: Wednesday\n" + LETTER, False), "other")

    def test_not_a_demand(self):
        c = inbox.classify
        self.assertEqual(c("We have received your request. There is no need to resubmit your request nor a "
                           "requirement to use our Privacy Centre form.", False), "acknowledged")
        self.assertEqual(c("We have received your email. The fastest way: submit the Removal form.", False),
                         "acknowledged")
        self.assertEqual(c("If we need to verify your identity, we will contact you. We have received your request.",
                           False), "acknowledged")
        self.assertEqual(c("We do not accept requests by email. Please use our privacy portal.", False), "use_form")
        self.assertEqual(c("You must submit the form at our privacy portal.", False), "use_form")
        self.assertEqual(c("Please submit the request form linked below.", False), "use_form")
        self.assertEqual(c("Wir haben Ihre Anfrage erhalten.", False), "acknowledged")
        self.assertEqual(c("Wir haben keine Daten zu Ihrer Person gespeichert.", False), "no_data")

    def test_their_ref(self):
        r = inbox.their_ref
        self.assertEqual(r("Your ticket number is: 48213"), "48213")
        self.assertEqual(r("Re: [#DSR-20931] Your privacy request"), "DSR-20931")
        self.assertEqual(r("Case #00123456 has been opened"), "00123456")
        self.assertIsNone(r("Please reference: the request above"))
        self.assertIsNone(r("Art. 12(3) GDPR"))
        self.assertIsNone(r("color &#1234; entity"))


class MoreRepliesTest(unittest.TestCase):
    """Phrasings seen in real automatic replies (paraphrased)."""

    def test_acknowledgements(self):
        c = inbox.classify
        self.assertEqual(c("Hi there! Thank you for your message. GDPR requests are usually processed within one "
                           "month. You may also use our privacy tool.", False), "acknowledged")
        self.assertEqual(c("Danke für Ihre Nachricht. DSGVO-Anfragen werden üblicherweise innerhalb eines Monats "
                           "bearbeitet.", False), "acknowledged")
        self.assertEqual(c("Your request has been forwarded to the appropriate team for review.", False),
                         "acknowledged")

    def test_email_refused(self):
        self.assertEqual(inbox.classify(
            "Thank you for reaching out. Please use our Privacy Request Center. That form is the designated method "
            "for GDPR requests. We do not respond to initial access requests at this email address.", False),
            "use_form")

    def test_html_in_plain_part(self):
        text = ('Thanks.<html><head><style>.b {color: #414141;}</style></head><body><p>Thanks for getting in '
                'touch with us.</p><p>Your request has been forwarded to the appropriate team.</p></body></html>')
        self.assertEqual(inbox.classify(text, False), "acknowledged")
        self.assertIsNone(inbox.their_ref(text))
        self.assertEqual(inbox.classify("&lt;&lt;Text below&gt;&gt; Thank you for your message.", False),
                         "acknowledged")

    def test_colour_code_is_not_a_ticket(self):
        self.assertIsNone(inbox.their_ref("font color #414141 and #fff"))
        self.assertEqual(inbox.their_ref("Ticket #414141"), "414141")  # labelled: a real ticket


class ModelEveryReplyTest(CollectTest):
    """With the local model on, every reply is asked about; a disagreement holds auto-marking."""

    def run_collect(self, llm_classify):
        with mock.patch.object(registry, "get", return_value=ACME):
            return inbox.collect(self.t, "tok", date(2026, 12, 16), api_get=self.fake_api,
                                 responses=Path(self.dir.name) / "responses", llm_cfg={"model": "m"},
                                 llm_classify=llm_classify)

    def test_disagreement_marks_nothing(self):
        got = self.run_collect(lambda cfg, text: ("no_data", "no data for this address"))
        self.assertEqual(got[0].category, "acknowledged")
        self.assertEqual(got[0].llm_category, "no_data")
        self.assertTrue(got[0].disputed)
        self.assertIsNone(got[0].marked)
        self.assertEqual(self.t.latest("acme").status, "sent")

    def test_agreement_still_marks(self):
        got = self.run_collect(lambda cfg, text: ("acknowledged", "confirms receipt"))
        self.assertFalse(got[0].disputed)
        self.assertEqual(got[0].marked, "acknowledged")

    def test_model_failure_falls_back_to_rules(self):
        from whmd import llm

        def broken(cfg, text):
            raise llm.LLMError("no answer")
        got = self.run_collect(broken)
        self.assertIsNone(got[0].llm_category)
        self.assertIn("no suggestion", got[0].llm)
        self.assertEqual(got[0].marked, "acknowledged")


class PartialAnswersTest(unittest.TestCase):
    """Replies that thank you for the request but say something that matters more."""

    def test_no_data_for_the_sending_address(self):
        text = ("Thank you for contacting our Privacy team. We received your request on December 16. "
                "We have no personal data linked to the email address you wrote from (a@example.org).")
        self.assertEqual(inbox.classify(text, False), "no_data")

    def test_confirm_control_of_address(self):
        text = ("Thank you for your request. We require each data subject to confirm control of their own "
                "email address before we can access, modify, or delete their data.")
        self.assertEqual(inbox.classify(text, False), "id_requested")

    def test_must_be_submitted_through_preferences(self):
        text = ("Thank you for your request. Each email address must be submitted separately through "
                "Acme Preferences and verified by clicking the link sent to that inbox.")
        self.assertEqual(inbox.classify(text, False), "use_form")
