import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

from whmd import letters, profile
from whmd.registry import Broker

PROFILE = {
    "full_name": "Erika Mustermann",
    "name_variants": ["E. Mustermann"],
    "emails": [
        {"address": "erika@example.org", "kind": "personal", "send_from": True, "share": True},
        {"address": "erika.m@oldjob.example", "kind": "former_work", "send_from": False, "share": True},
        {"address": "secret@example.org", "kind": "personal", "send_from": False, "share": False},
    ],
    "phones": [{"number": "+49 151 0000 0000", "kind": "private_mobile", "share": True}],
    "linkedin_url": "https://www.linkedin.com/in/erika-example/",
    "employers": [{"company": "Old Job GmbH", "job_title": "Engineer", "from": "2019-01", "to": "2023-01"}],
    "extra_identifiers": [{"label": "Ref", "value": "123", "share": False}],
}
US = Broker(id="acme", name="Acme Data", priority=1, privacy_email="privacy@acme.example", country="US")
DE = Broker(id="dedata", name="DE Data", priority=2, privacy_email="datenschutz@de.example",
            country="DE", request_language="de")
FORM = Broker(id="formonly", name="Form Only", priority=1, web_form="https://forms.example/x")


class IdentifierTest(unittest.TestCase):
    def test_lists_shared_identifiers_only(self):
        text = "\n".join(profile.identifier_lines(PROFILE))
        self.assertIn("Erika Mustermann (also written: E. Mustermann)", text)
        self.assertIn("erika.m@oldjob.example (former work address, no longer in use)", text)
        self.assertIn("+49 151 0000 0000 (private mobile)", text)
        self.assertIn("- Former employer: Old Job GmbH, Engineer", text)
        self.assertNotIn("secret@example.org", text)
        self.assertNotIn("123", text)


class TitleTest(unittest.TestCase):
    def test_title_in_name_line(self):
        p = dict(PROFILE, title="Ms")
        self.assertTrue(profile.identifier_lines(p)[0].startswith("- Name: Ms Erika Mustermann"))
        self.assertTrue(profile.identifier_lines(p, "de")[0].startswith("- Name: Frau Erika Mustermann"))

    def test_other_and_missing_titles(self):
        self.assertEqual(profile.display_name(dict(PROFILE, title="Dr"), "de"), "Dr Erika Mustermann")
        self.assertEqual(profile.display_name(dict(PROFILE, title="Mx"), "de"), "Erika Mustermann")
        self.assertEqual(profile.display_name(PROFILE), "Erika Mustermann")


class VariantsTest(unittest.TestCase):
    def test_drops_repeats_of_full_name(self):
        p = dict(PROFILE, name_variants=["Erika Mustermann", "Érika Mustermann", "Érika Mustermann", ""])
        self.assertEqual(profile.identifier_lines(p)[0],
                         "- Name: Erika Mustermann (also written: Érika Mustermann)")


class LoadProfileTest(unittest.TestCase):
    def test_rejects_missing_and_sample_profiles(self):
        with tempfile.TemporaryDirectory() as d:
            p, ex = Path(d) / "profile.json", Path(d) / "example.json"
            with self.assertRaises(profile.ProfileError):
                profile.load(p, ex)
            ex.write_text(json.dumps({"full_name": "First Last"}))
            p.write_text(json.dumps({"full_name": "First Last", "emails": []}))
            with self.assertRaisesRegex(profile.ProfileError, "sample name"):
                profile.load(p, ex)
            p.write_text(json.dumps({"full_name": "Erika", "emails": [{"address": "a@b.c"}]}))
            with self.assertRaisesRegex(profile.ProfileError, "send_from"):
                profile.load(p, ex)
            p.write_text(json.dumps(PROFILE))
            self.assertEqual(profile.load(p, ex)["full_name"], "Erika Mustermann")
            p.write_text("{\"full_name\": \"Erika\",}")
            with self.assertRaisesRegex(profile.ProfileError, "not valid JSON"):
                profile.load(p, ex)

    def test_rejects_sample_values_that_would_go_into_letters(self):
        example = {"full_name": "First Last", "name_variants": ["F. Last"],
                   "employers": [{"company": "Former Employer GmbH", "job_title": "Your title there"}]}
        data = dict(PROFILE, name_variants=["F. Last"],
                    employers=[{"company": "Old Job GmbH", "job_title": "Your title there"}])
        self.assertEqual(profile.leftover_samples(data, example),
                         ["name_variants[0]", "employers[0].job_title"])
        self.assertEqual(profile.leftover_samples(PROFILE, example), [])

    def test_shipped_example_is_all_samples(self):
        # every letter field of the example counts as a sample, so an unedited copy is refused
        example = json.loads(profile.EXAMPLE.read_text())
        self.assertIn("employers[0].job_title", profile.leftover_samples(example, example))
        self.assertIn("name_variants[1]", profile.leftover_samples(example, example))


class RenderTest(unittest.TestCase):
    def test_english_letter_for_non_eu_company(self):
        subject, body = letters.render("access", US, PROFILE)
        self.assertEqual(subject, "Data subject access request under Art. 15 GDPR - Erika Mustermann")
        self.assertIn("Art. 3(2) GDPR", body)
        self.assertIn("Art. 15(1)(g)", body)
        self.assertIn("date on which you first obtained each item", body)
        self.assertIn("I am writing from erika@example.org", body)
        self.assertNotIn("$", body)

    def test_german_letter_for_german_company(self):
        subject, body = letters.render("access", DE, PROFILE)
        self.assertTrue(subject.startswith("Auskunftsersuchen nach Art. 15 DSGVO"))
        self.assertNotIn("Art. 3 Abs. 2", body)  # a German company is under the GDPR anyway
        self.assertIn("frühere berufliche Adresse", body)
        self.assertIn("erstmals erhalten", body)

    def test_draft_file_has_channel_on_top(self):
        with tempfile.TemporaryDirectory() as d:
            path = letters.write_draft("access", US, PROFILE, date(2026, 12, 15), Path(d))
            self.assertEqual(path.name, "2026-12-15-acme-access.txt")
            head = path.read_text().splitlines()[:3]
            self.assertEqual(head, ["From: erika@example.org", "To: privacy@acme.example",
                                    "Subject: Data subject access request under Art. 15 GDPR - Erika Mustermann"])
            form = letters.write_draft("access", FORM, PROFILE, date(2026, 12, 15), Path(d)).read_text()
            self.assertIn("Web form: https://forms.example/x (paste the text below)", form)


if __name__ == "__main__":
    unittest.main()


class ErasureLetterTest(unittest.TestCase):
    def test_english(self):
        subject, body = letters.render("erasure", US, PROFILE)
        self.assertIn("Art. 17 GDPR", subject)
        self.assertIn("Erika Mustermann", subject)
        for needed in ("Art. 21(2) GDPR", "same name", "strictly necessary", "Art. 19 GDPR", "Art. 17(2) GDPR",
                       "erika@example.org", "short confirmation", "Art. 3(2)"):
            self.assertIn(needed, body)
        self.assertNotIn("$", body)
        self.assertNotIn("secret@example.org", body)

    def test_german(self):
        subject, body = letters.render("erasure", DE, PROFILE)
        self.assertTrue(subject.startswith("Antrag auf Löschung"))
        for needed in ("Art. 21 Abs. 2 DSGVO", "gleichem Namen", "unbedingt Notwendige", "Art. 19 DSGVO",
                       "Frau" if PROFILE.get("title") == "Ms" else "Sehr geehrte"):
            self.assertIn(needed, body)
        self.assertNotIn("$", body)
        self.assertNotIn("Art. 3 Abs. 2", body)  # EEA company: no scope sentence

    def test_reflowed_for_sending(self):
        _, body = letters.render("erasure", US, PROFILE)
        out = letters.reflow(body)
        self.assertIn("2. Objection to direct marketing (Art. 21(2) GDPR). I object", out)
        self.assertIn("- Name: Erika Mustermann", out)
