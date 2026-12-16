import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "check_addresses", Path(__file__).resolve().parent.parent / "scripts" / "check_addresses.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


def fake(answers):
    return lambda name, rtype: answers[(name, rtype)]


class VerdictTest(unittest.TestCase):
    def test_mx(self):
        ok, why = check.verdict("acme.example", fake({("acme.example", "MX"): {
            "Status": 0, "Answer": [{"type": 15, "data": "10 mx1.acme.example."}]}}))
        self.assertTrue(ok)
        self.assertIn("mx1.acme.example", why)

    def test_nxdomain(self):
        self.assertEqual(check.verdict("gone.example", fake({("gone.example", "MX"): {"Status": 3}}))[0], False)

    def test_null_mx(self):
        ok, _ = check.verdict("nomail.example", fake({("nomail.example", "MX"): {
            "Status": 0, "Answer": [{"type": 15, "data": "0 ."}]}}))
        self.assertFalse(ok)

    def test_falls_back_to_address_record(self):
        answers = {("a.example", "MX"): {"Status": 0},
                   ("a.example", "A"): {"Status": 0, "Answer": [{"type": 1, "data": "192.0.2.1"}]}}
        self.assertTrue(check.verdict("a.example", fake(answers))[0])
        answers = {("b.example", "MX"): {"Status": 0}, ("b.example", "A"): {"Status": 0},
                   ("b.example", "AAAA"): {"Status": 0}}
        self.assertFalse(check.verdict("b.example", fake(answers))[0])

    def test_server_failure_is_not_dead(self):
        self.assertIsNone(check.verdict("x.example", fake({("x.example", "MX"): {"Status": 2}}))[0])


if __name__ == "__main__":
    unittest.main()
