import unittest

from whmd import brokers_page, registry


class BrokersPageTest(unittest.TestCase):
    def test_committed_page_is_up_to_date(self):
        self.assertEqual(
            brokers_page.PAGE.read_text(encoding="utf-8"), brokers_page.render(),
            "BROKERS.md is out of date: run `python3 -m whmd brokers --markdown > BROKERS.md`")

    def test_every_company_has_a_section(self):
        page = brokers_page.render()
        for b in registry.load():
            self.assertIn(f'<a id="{b.id}"></a>', page)
            self.assertIn(f"](#{b.id})", page)

    def test_default_and_missing_how_to(self):
        known = registry.Broker(id="x", name="X", priority=3, privacy_email="p@x.example")
        unknown = registry.Broker(id="y", name="Y", priority=3)
        page = brokers_page.render([known, unknown])
        self.assertIn("`python3 -m whmd draft x`", page)
        self.assertIn("No privacy contact found yet.", page)


if __name__ == "__main__":
    unittest.main()
