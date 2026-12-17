import base64
import hashlib
import json
import tempfile
import unittest
import urllib.parse
from pathlib import Path
from unittest import mock

from whmd import gmail

CLIENT = {"installed": {"client_id": "abc.apps.googleusercontent.com", "client_secret": "s3cret",
                        "token_uri": "https://oauth2.googleapis.com/token", "redirect_uris": ["http://localhost"]}}


class OAuthTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.client = Path(self.dir.name) / "client.json"
        self.token = Path(self.dir.name) / "token.json"
        self.client.write_text(json.dumps(CLIENT))

    def tearDown(self):
        self.dir.cleanup()

    def test_pkce_challenge_matches_verifier(self):
        verifier, challenge = gmail.pkce_pair()
        expected = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(challenge, expected)
        self.assertTrue(43 <= len(verifier) <= 128)

    def test_auth_url_asks_only_send_and_read(self):
        url = gmail.auth_url(CLIENT["installed"], "http://127.0.0.1:5000/", "chal", "st")
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
        self.assertEqual(q["scope"][0].split(), gmail.SCOPES)
        self.assertEqual(q["code_challenge_method"], ["S256"])
        self.assertEqual(q["access_type"], ["offline"])
        self.assertEqual(q["state"], ["st"])

    def test_rejects_missing_or_wrong_client(self):
        with self.assertRaisesRegex(gmail.GmailError, "not found"):
            gmail.load_client(Path(self.dir.name) / "nope.json")
        self.client.write_text(json.dumps({"web": {}}))
        with self.assertRaisesRegex(gmail.GmailError, "Desktop app"):
            gmail.load_client(self.client)

    def test_valid_token_is_reused(self):
        self.token.write_text(json.dumps({"access_token": "A", "refresh_token": "R", "expires_at": 2000}))
        with mock.patch.object(gmail, "_post") as post:
            self.assertEqual(gmail.access_token(self.client, self.token, now=lambda: 1000), "A")
            post.assert_not_called()

    def test_expired_token_is_refreshed_and_keeps_refresh_token(self):
        self.token.write_text(json.dumps({"access_token": "A", "refresh_token": "R", "expires_at": 10}))
        with mock.patch.object(gmail, "_post", return_value={"access_token": "B", "expires_in": 3600}) as post:
            self.assertEqual(gmail.access_token(self.client, self.token, now=lambda: 1000), "B")
            self.assertEqual(post.call_args[0][1]["grant_type"], "refresh_token")
        saved = json.loads(self.token.read_text())
        self.assertEqual(saved["refresh_token"], "R")
        self.assertEqual(oct(self.token.stat().st_mode & 0o777), "0o600")

    def test_revoked_token_says_how_to_fix(self):
        self.token.write_text(json.dumps({"access_token": "A", "refresh_token": "R", "expires_at": 0}))
        with mock.patch.object(gmail, "_post", side_effect=gmail.GmailError("400 invalid_grant")):
            with self.assertRaisesRegex(gmail.GmailError, "gmail connect"):
                gmail.access_token(self.client, self.token, now=lambda: 1000)

    def test_not_connected(self):
        with self.assertRaisesRegex(gmail.GmailError, "not connected"):
            gmail.access_token(self.client, self.token)


if __name__ == "__main__":
    unittest.main()
