import unittest

from whmd import registry


class RegistryFileTest(unittest.TestCase):
    def test_shipped_registry_is_valid(self):
        import json
        data = json.loads(registry.REGISTRY.read_text())
        self.assertEqual(registry.validate(data), [])

    def test_sorted_by_priority(self):
        priorities = [b.priority for b in registry.load()]
        self.assertEqual(priorities, sorted(priorities))

    def test_known_holders_are_contactable(self):
        for broker_id in ("lusha", "pipecorn"):
            b = registry.get(broker_id)
            self.assertEqual(b.priority, 1)
            self.assertTrue(b.contactable, broker_id)

    def test_unknown_id(self):
        with self.assertRaises(KeyError):
            registry.get("no-such-company")


class ValidateTest(unittest.TestCase):
    def test_catches_problems(self):
        data = {"brokers": [
            {"id": "a", "name": "A", "priority": 9, "privacy_email": "not-an-email"},
            {"id": "a", "name": "A2", "priority": 1, "web_form": "http://x", "parent": "zzz"},
            {"name": "B", "priority": 1, "colour": "red"},
        ]}
        problems = " | ".join(registry.validate(data))
        for expected in ("priority must be 1-4", "bad e-mail", "duplicate id", "https URL",
                         "parent zzz", "missing id", "unknown field colour"):
            self.assertIn(expected, problems)

    def test_channel_prefers_email(self):
        b = registry.Broker(id="x", name="X", priority=1, privacy_email="p@x.com", web_form="https://x")
        self.assertEqual(b.channel, "e-mail p@x.com")
        self.assertFalse(registry.Broker(id="y", name="Y", priority=3).contactable)


if __name__ == "__main__":
    unittest.main()
