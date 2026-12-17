import io
import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

from whmd import inbox, llm, registry, tracker

CFG = {"enabled": True, "url": "http://127.0.0.1:11434", "model": "m", "think": False}


def write(path, data):
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


class LoadTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.p = Path(self.dir.name) / "llm.json"

    def tearDown(self):
        self.dir.cleanup()

    def test_off_without_file_or_when_disabled(self):
        self.assertIsNone(llm.load(self.p))
        self.assertIsNone(llm.load(write(self.p, dict(CFG, enabled=False))))

    def test_local_only(self):
        self.assertEqual(llm.load(write(self.p, CFG))["model"], "m")
        for url in ("http://[::1]:11434", "http://localhost:11434"):
            self.assertIsNotNone(llm.load(write(self.p, dict(CFG, url=url))))
        for url in ("https://api.example.com", "http://192.168.1.20:11434", "http://127.0.0.1.evil.example"):
            with self.assertRaises(llm.LLMError):
                llm.load(write(self.p, dict(CFG, url=url)))

    def test_needs_model(self):
        with self.assertRaises(llm.LLMError):
            llm.load(write(self.p, dict(CFG, model="")))


class ChatTest(unittest.TestCase):
    def test_request_shape(self):
        seen = {}

        class Resp(io.BytesIO):
            def __enter__(self): return self
            def __exit__(self, *a): pass

        def opener(req, timeout):
            seen["url"], seen["body"] = req.full_url, json.loads(req.data)
            return Resp(json.dumps({"message": {"content": "hi"}}).encode())
        self.assertEqual(llm.chat(CFG, "sys", "user", {"type": "object"}, opener=opener), "hi")
        self.assertEqual(seen["url"], "http://127.0.0.1:11434/api/chat")
        self.assertEqual(seen["body"]["format"], {"type": "object"})
        self.assertFalse(seen["body"]["stream"])
        self.assertIs(seen["body"]["think"], False)


class ClassifyTest(unittest.TestCase):
    def test_valid_answer(self):
        fake = lambda *a: json.dumps({"category": "id_requested", "reason": "asks for a passport"})
        self.assertEqual(llm.classify(CFG, "text", chat=fake), ("id_requested", "asks for a passport"))

    def test_rejects_answers_outside_the_categories(self):
        for raw in ('{"category": "send_password", "reason": ""}', "not json"):
            with self.assertRaises(llm.LLMError):
                llm.classify(CFG, "text", chat=lambda *a, raw=raw: raw)


class SummaryTest(unittest.TestCase):
    def test_gather_reads_text_and_lists_the_rest(self):
        with tempfile.TemporaryDirectory() as d:
            f = Path(d)
            (f / "message.txt").write_text("We hold your e-mail.")
            (f / "export.csv").write_text("field,value\nemail,erika@example.org\n")
            (f / "report.pdf").write_bytes(b"%PDF")
            (f / "summary.txt").write_text("old summary")
            text, skipped = llm.gather(f)
            self.assertIn("=== export.csv ===", text)
            self.assertNotIn("old summary", text)
            self.assertEqual(skipped, ["report.pdf"])
            self.assertTrue(llm.gather(f, limit=10)[0].endswith("at once]"))


class InboxSuggestionTest(unittest.TestCase):
    def test_model_suggests_for_unclear_replies_but_never_marks(self):
        import base64
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        t = tracker.Tracker(Path(d.name) / "r.sqlite")
        self.addCleanup(t.close)
        r = t.create("acme", "access", "e-mail", None, date(2026, 12, 16))
        t.mark("acme", "sent", date(2026, 12, 16))
        t.set_gmail(r.id, "T1", "M0")

        def api(path, token, params=None):
            if path == "profile":
                return {"emailAddress": "me@example.org"}
            if path == "settings/sendAs":
                return {"sendAs": [{"sendAsEmail": "me@example.org", "isPrimary": True}]}
            if path == "threads/T1":
                return {"messages": [{"id": "M1"}]}
            if path == "messages":
                return {"messages": []}
            return {"id": "M1", "threadId": "T1", "payload": {
                "headers": [{"name": "From", "value": "privacy@acme.example"}, {"name": "Subject", "value": "Hm"},
                            {"name": "Date", "value": "Wed, 16 Dec 2026 10:00:00 +0100"}],
                "mimeType": "text/plain", "body": {"data": base64.urlsafe_b64encode(b"Send us your passport scan.").decode()}}}

        acme = registry.Broker(id="acme", name="Acme", priority=1, privacy_email="privacy@acme.example")
        with mock.patch.object(registry, "get", return_value=acme), \
                mock.patch.object(inbox, "classify", return_value="other"):
            got = inbox.collect(t, "tok", date(2026, 12, 16), api_get=api, responses=Path(d.name) / "resp",
                                llm_cfg=CFG, llm_classify=lambda cfg, text: ("id_requested", "wants a passport"))
        self.assertEqual(got[0].llm, "id_requested (wants a passport)")
        self.assertEqual(t.latest("acme").status, "sent")  # suggestion only
        self.assertEqual(t.db.execute("SELECT llm_suggestion FROM messages").fetchone()[0],
                         "id_requested (wants a passport)")


if __name__ == "__main__":
    unittest.main()
