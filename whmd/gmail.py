"""Connection to the user's Gmail through the Gmail API (OAuth 2.0 for desktop apps).

Standard library only. The OAuth client (downloaded from Google Cloud) and the token
live in the git-ignored private/ folder:

- private/gmail_client.json: the "Desktop app" client from Google Cloud
- private/gmail_token.json: access and refresh token, written by `whmd gmail connect`

Scopes: send mail and read mail. Nothing else (no delete, no settings changes).
"""
from __future__ import annotations

import base64
import hashlib
import http.server
import json
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CLIENT = ROOT / "private" / "gmail_client.json"
TOKEN = ROOT / "private" / "gmail_token.json"

SCOPES = ["https://www.googleapis.com/auth/gmail.send",
          "https://www.googleapis.com/auth/gmail.readonly"]
AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://gmail.googleapis.com/gmail/v1/users/me"


class GmailError(Exception):
    pass


# --- OAuth helpers ---------------------------------------------------------------
def load_client(path: Path = CLIENT) -> dict:
    if not path.exists():
        raise GmailError(f"{path} not found: download the Desktop app client from Google Cloud "
                         "and save it there (see README, Gmail connection)")
    data = json.loads(path.read_text())
    if "installed" not in data:
        raise GmailError(f"{path.name} is not a Desktop app client (create one of type 'Desktop app')")
    return data["installed"]


def pkce_pair() -> tuple[str, str]:
    """(verifier, challenge) for PKCE with S256 (RFC 7636)."""
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def auth_url(client: dict, redirect_uri: str, challenge: str, state: str) -> str:
    return AUTH_URL + "?" + urllib.parse.urlencode({
        "client_id": client["client_id"],
        "redirect_uri": redirect_uri,
        "response_type": "code",
        "scope": " ".join(SCOPES),
        "code_challenge": challenge,
        "code_challenge_method": "S256",
        "state": state,
        "access_type": "offline",  # ask for a refresh token
        "prompt": "consent",       # so a refresh token is returned every time
    })


def _post(url: str, fields: dict) -> dict:
    req = urllib.request.Request(url, data=urllib.parse.urlencode(fields).encode(), method="POST")
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise GmailError(f"Google refused the token request: {e.code} {e.read().decode(errors='ignore')[:300]}")


def _save_token(token: dict, path: Path = TOKEN) -> None:
    token = dict(token)
    token["expires_at"] = int(time.time()) + int(token.pop("expires_in", 0)) - 60
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    path.write_text(json.dumps(token, indent=2))
    path.chmod(0o600)


def connect(client_path: Path = CLIENT, token_path: Path = TOKEN, open_browser=webbrowser.open) -> None:
    """Run the browser consent flow once and store the token."""
    client = load_client(client_path)
    verifier, challenge = pkce_pair()
    state = secrets.token_urlsafe(16)
    result: dict = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 (http.server API)
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" not in query and "error" not in query:
                self.send_response(404)
                self.end_headers()
                return
            result.update({k: v[0] for k, v in query.items()})
            ok = "code" in query and query.get("state", [""])[0] == state
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            msg = ("whohasmydata is connected to Gmail. You can close this tab." if ok
                   else "Connection failed. Go back to the terminal.")
            self.wfile.write(f"<html><body><p>{msg}</p></body></html>".encode())

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    redirect_uri = f"http://127.0.0.1:{server.server_port}/"
    url = auth_url(client, redirect_uri, challenge, state)
    thread = threading.Thread(target=server.handle_request, daemon=True)
    thread.start()
    print("Opening Google's approval page. If it doesn't open, visit:\n" + url)
    open_browser(url)
    thread.join(timeout=300)
    server.server_close()

    if not result:
        raise GmailError("no answer from the browser within 5 minutes")
    if "error" in result:
        raise GmailError(f"Google returned an error: {result['error']}")
    if result.get("state") != state:
        raise GmailError("the answer from the browser did not match this request (state mismatch)")
    token = _post(client["token_uri"], {
        "client_id": client["client_id"],
        "client_secret": client["client_secret"],
        "code": result["code"],
        "code_verifier": verifier,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    })
    if "refresh_token" not in token:
        raise GmailError("Google did not return a refresh token; remove the app's access in your Google "
                         "account (Security → Third-party access) and connect again")
    _save_token(token, token_path)


def access_token(client_path: Path = CLIENT, token_path: Path = TOKEN, now=time.time) -> str:
    """A valid access token, refreshed when it has expired."""
    if not token_path.exists():
        raise GmailError("not connected yet: run `python3 -m whmd gmail connect`")
    token = json.loads(token_path.read_text())
    if token.get("access_token") and now() < token.get("expires_at", 0):
        return token["access_token"]
    client = load_client(client_path)
    try:
        fresh = _post(client["token_uri"], {
            "client_id": client["client_id"],
            "client_secret": client["client_secret"],
            "refresh_token": token["refresh_token"],
            "grant_type": "refresh_token",
        })
    except GmailError as e:
        if "invalid_grant" in str(e):
            raise GmailError("Gmail access has expired or was revoked (apps in 'Testing' expire after "
                             "7 days): run `python3 -m whmd gmail connect` again")
        raise
    fresh.setdefault("refresh_token", token["refresh_token"])
    _save_token(fresh, token_path)
    return fresh["access_token"]


# --- API -------------------------------------------------------------------------
def api_get(path: str, token: str, params: dict | None = None) -> dict:
    url = f"{API}/{path}" + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    req = urllib.request.Request(url, headers={"Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise GmailError(f"Gmail API error {e.code} on {path}: {e.read().decode(errors='ignore')[:300]}")


def check(token: str | None = None, api_get=None) -> dict:
    """Account address and the addresses it may send from."""
    token = token or access_token()
    api_get = api_get or globals()["api_get"]
    profile = api_get("profile", token)
    send_as = api_get("settings/sendAs", token).get("sendAs", [])
    return {"account": profile.get("emailAddress"),
            "send_as": [s.get("sendAsEmail") for s in send_as if s.get("verificationStatus", "accepted") == "accepted"
                        or s.get("isPrimary")]}


def api_post(path: str, token: str, payload: dict) -> dict:
    req = urllib.request.Request(f"{API}/{path}", data=json.dumps(payload).encode(), method="POST",
                                 headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        raise GmailError(f"Gmail API error {e.code} on {path}: {e.read().decode(errors='ignore')[:300]}")


def build_message(sender: str, to: str, subject: str, body: str, in_reply_to: str | None = None,
                  references: str | None = None) -> bytes:
    """A plain-text UTF-8 e-mail (names with accents stay intact); a reply if in_reply_to is given."""
    from email.message import EmailMessage
    from email.utils import formatdate, make_msgid
    msg = EmailMessage()
    msg["From"] = sender
    msg["To"] = to
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=sender.split("@")[-1])
    if in_reply_to:
        msg["In-Reply-To"] = in_reply_to
        msg["References"] = f"{references} {in_reply_to}".strip() if references else in_reply_to
    msg.set_content(body, charset="utf-8")
    return msg.as_bytes()


def send(sender: str, to: str, subject: str, body: str, token: str | None = None, thread_id: str | None = None,
         in_reply_to: str | None = None, references: str | None = None) -> dict:
    """Send one e-mail, in an existing thread if thread_id is given; returns Gmail's {"id", "threadId"}."""
    token = token or access_token()
    raw = base64.urlsafe_b64encode(build_message(sender, to, subject, body, in_reply_to, references)).decode()
    payload = {"raw": raw}
    if thread_id:
        payload["threadId"] = thread_id
    return api_post("messages/send", token, payload)
