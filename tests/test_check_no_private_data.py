import importlib.util
import unittest
from pathlib import Path

_spec = importlib.util.spec_from_file_location(
    "check_no_private_data",
    Path(__file__).resolve().parent.parent / "scripts" / "check_no_private_data.py",
)
guard = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(guard)


class BlockedPathTest(unittest.TestCase):
    def test_private_folder_is_blocked(self):
        self.assertTrue(guard.is_blocked("private/profile.json"))
        self.assertTrue(guard.is_blocked("private/responses/lusha/export.csv"))

    def test_secrets_are_blocked(self):
        self.assertTrue(guard.is_blocked(".env"))
        self.assertTrue(guard.is_blocked("prod.env"))
        self.assertTrue(guard.is_blocked("gmail_token.json"))
        self.assertTrue(guard.is_blocked("requests.sqlite"))

    def test_normal_files_pass(self):
        self.assertFalse(guard.is_blocked("brokers/registry.json"))
        self.assertFalse(guard.is_blocked("examples/profile.example.json"))
        self.assertFalse(guard.is_blocked("whmd/tracker.py"))


class LeakTest(unittest.TestCase):
    profile = {
        "_help": "notes are ignored",
        "full_name": "Erika Mustermann",
        "emails": [{"address": "erika.m@example.org", "kind": "personal"}],
        "phones": [{"number": "+49 151 2345 6789", "kind": "private_mobile"}],
        "language": "en",
    }

    def values(self):
        return guard.sensitive_values(self.profile)

    def test_notes_and_short_values_are_skipped(self):
        values = self.values()
        self.assertNotIn("notes are ignored", values)
        self.assertNotIn("en", values)
        self.assertNotIn("personal", values)

    def test_placeholders_from_example_are_skipped(self):
        values = guard.sensitive_values(self.profile, example={"full_name": "Erika Mustermann"})
        self.assertNotIn("Erika Mustermann", values)

    def test_finds_email_case_insensitive(self):
        self.assertEqual(guard.find_leaks("Contact: ERIKA.M@example.org", self.values()),
                         ["erika.m@example.org"])

    def test_finds_phone_with_other_spacing(self):
        self.assertEqual(guard.find_leaks("call 0151-23456789 now", self.values()),
                         ["+49 151 2345 6789"])

    def test_clean_text_passes(self):
        self.assertEqual(guard.find_leaks("privacy@lusha.com", self.values()), [])


if __name__ == "__main__":
    unittest.main()
