"""Collect the companies' replies from Gmail, and nothing else.

Scope: Gmail is asked only for (1) the threads `whm send` started, which hold just our
letter and the company's answers, and (2) messages *from the company's own domains*
received since the request was sent. The inbox is never listed without such a sender
filter, and every message's From header is checked again before its content is fetched.

Replies are untrusted: this module saves and sorts them, it never follows links in
them, downloads from links, or answers them.
"""
from __future__ import annotations

import base64
import html
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from email.utils import parseaddr, parsedate_to_datetime
from pathlib import Path

from . import gmail, registry, tracker

RESPONSES = registry.ROOT / "private" / "responses"
# Requests whose replies we still collect (later messages can follow a first answer).
OPEN = ("sent", "acknowledged", "id_requested", "extended", "data_received", "no_data")
# Statuses inbox may set by itself; anything else is only suggested.
AUTO = {"acknowledged": ("sent",), "extended": ("sent", "acknowledged")}


def search_query(domains: list[str], since: date) -> str:
    """A Gmail search for mail from these domains only, since a day before `since`."""
    if not domains:
        raise ValueError("no sender domain: refusing an unfiltered inbox search")
    senders = " OR ".join(f"from:{d}" for d in domains)
    return f"({senders}) after:{(since - timedelta(days=1)).strftime('%Y/%m/%d')}"


def from_company(sender: str, domains: list[str]) -> bool:
    """True if the address belongs to one of the domains (or a subdomain of one)."""
    address = parseaddr(sender)[1].lower()
    host = address.rpartition("@")[2]
    return bool(host) and any(host == d or host.endswith("." + d) for d in domains)


RULES = [  # first match wins; English and German
    ("id_requested", r"verify your identity|proof of identity|identity verification|copy of (your|a) (passport|id)|"
                     r"identität (zu )?(bestätigen|nachweisen)|ausweis"),
    ("extended", r"extend(ed|ing)? (the|our) (deadline|period|time)|additional two months|further two months|"
                 r"article 12\(3\)|art\. 12 ?\(3\)|fristverlängerung|um zwei (weitere )?monate"),
    ("no_data", r"(do not|don't|did not|could not) (hold|have|find|locate) any (personal )?(data|information)|"
                r"no (personal )?(data|information|records?) (about|relating to|associated with) you|"
                r"keine (personenbezogenen )?daten"),
    ("use_form", r"(submit|use|fill (in|out)) (the|our) .{0,30}(form|portal|privacy cent(er|re))|"
                 r"please (use|submit) .{0,40}form"),
    ("data_received", r"(attached|enclosed|please find) .{0,40}(copy|export|data|report)|your data (export|report)"),
    ("acknowledged", r"(we have |we've )?receiv(ed|ing) your (email|e-mail|request|message)|acknowledg|"
                     r"eingang (ihrer|deiner) (anfrage|e-mail)"),
]


def classify(text: str, has_attachment: bool) -> str:
    low = text.lower()
    for category, pattern in RULES:
        if re.search(pattern, low):
            return "data_received" if has_attachment and category in ("acknowledged", "use_form") else category
    return "data_received" if has_attachment else "other"


def _text(part: dict) -> str:
    """Plain text of a message payload (HTML stripped as a fallback)."""
    plain, rich = [], []

    def walk(p):
        data = p.get("body", {}).get("data")
        if data and not p.get("filename"):
            raw = base64.urlsafe_b64decode(data).decode("utf-8", errors="replace")
            (plain if p.get("mimeType") == "text/plain" else rich if p.get("mimeType") == "text/html" else []).append(raw)
        for q in p.get("parts", []) or []:
            walk(q)
    walk(part)
    if plain:
        return "\n".join(plain)
    return html.unescape(re.sub(r"<[^>]+>", " ", "\n".join(rich)))


def _attachments(part: dict) -> list[dict]:
    found = []

    def walk(p):
        if p.get("filename") and p.get("body", {}).get("attachmentId"):
            found.append({"filename": p["filename"], "id": p["body"]["attachmentId"]})
        for q in p.get("parts", []) or []:
            walk(q)
    walk(part)
    return found


def safe_name(name: str) -> str:
    name = re.sub(r"[^A-Za-z0-9._ -]", "_", Path(name).name).strip(" .")
    return name[:100] or "attachment"


@dataclass
class Reply:
    broker_id: str
    gmail_id: str
    received: date
    sender: str
    subject: str
    category: str
    folder: Path
    attachments: list[str] = field(default_factory=list)
    marked: str | None = None
    current: str | None = None  # status of the request after this run


def collect(t: tracker.Tracker, token: str, today: date, api_get=gmail.api_get,
            responses: Path = RESPONSES) -> list[Reply]:
    me = {a.lower() for a in gmail.check(token=token, api_get=api_get)["send_as"]}
    new = []
    for req in t.all():
        if req.status not in OPEN or req.sent_on is None:
            continue
        broker = registry.get(req.broker_id)
        ids = []
        thread_id, _ = t.gmail_ids(req.id)
        if thread_id:
            ids += [m["id"] for m in api_get(f"threads/{thread_id}", token, {"format": "minimal"})["messages"]]
        if broker.domains:
            q = search_query(broker.domains, req.sent_on)
            ids += [m["id"] for m in api_get("messages", token, {"q": q, "maxResults": 50}).get("messages", [])]
        for gid in dict.fromkeys(ids):
            if t.seen_message(gid):
                continue
            meta = api_get(f"messages/{gid}", token, {"format": "metadata", "metadataHeaders": ["From"]})
            sender = next((h["value"] for h in meta["payload"]["headers"] if h["name"].lower() == "from"), "")
            in_thread = meta.get("threadId") == thread_id
            if parseaddr(sender)[1].lower() in me:
                continue  # our own letter in the thread
            if not (in_thread or from_company(sender, broker.domains)):
                continue  # search matched loosely; never fetch the content of someone else's mail
            new.append(_save(t, req, broker.id, gid, token, api_get, responses))
    for r in new:
        allowed_from = AUTO.get(r.category)
        current = t.latest(r.broker_id, _kind_of(t, r))
        if allowed_from and current and current.status in allowed_from:
            current = t.mark(r.broker_id, r.category, r.received, kind=current.kind, note=f"whm inbox: {r.subject[:80]}")
            r.marked = r.category
        r.current = current.status if current else None
    return new


def _kind_of(t: tracker.Tracker, r: Reply) -> str:
    return t.request_of_message(r.gmail_id)


def _save(t, req, broker_id, gid, token, api_get, responses) -> Reply:
    msg = api_get(f"messages/{gid}", token, {"format": "full"})
    headers = {h["name"].lower(): h["value"] for h in msg["payload"]["headers"]}
    try:
        received = parsedate_to_datetime(headers.get("date", "")).date()
    except (TypeError, ValueError):
        received = datetime.fromtimestamp(int(msg.get("internalDate", 0)) / 1000).date()
    attachments = _attachments(msg["payload"])
    folder = responses / broker_id / f"{received.isoformat()}-{gid[-8:]}"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    text = _text(msg["payload"])
    body = (f"From: {headers.get('from', '')}\nTo: {headers.get('to', '')}\nDate: {headers.get('date', '')}\n"
            f"Subject: {headers.get('subject', '')}\nGmail-Id: {gid}\n\n{text}")
    (folder / "message.txt").write_text(body, encoding="utf-8")
    (folder / "message.txt").chmod(0o600)
    saved = []
    for a in attachments:
        data = api_get(f"messages/{gid}/attachments/{a['id']}", token)["data"]
        path = folder / safe_name(a["filename"])
        path.write_bytes(base64.urlsafe_b64decode(data))
        path.chmod(0o600)
        saved.append(path.name)
    category = classify(headers.get("subject", "") + "\n" + text, bool(saved))
    t.add_message(gid, req.id, received, headers.get("from", ""), headers.get("subject", ""), category,
                  str(folder.relative_to(registry.ROOT)) if folder.is_relative_to(registry.ROOT) else str(folder))
    return Reply(broker_id, gid, received, headers.get("from", ""), headers.get("subject", ""), category, folder, saved)
