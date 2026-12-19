"""Collect the companies' replies from Gmail, and nothing else.

Scope: Gmail is asked only for (1) the threads `whmd send` started, which hold just our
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


RULES = [  # (category, pattern) checked in order, first match wins; English and German
    ("id_requested", r"verify your identity|proof of (your )?identity|identity verification|copy of (your|a) (passport|id)|"
                     r"(government|photo)[- ]issued id|confirm (control|ownership) of (your|their)( own)? e-?mail|identität (zu )?(bestätigen|nachweisen|prüfen)|ausweis"),
    ("extended", r"extend(ed|ing)? (the|our) (deadline|period|time|response time)|(additional|further) two months|"
                 r"art(icle|\.) ?12 ?\(3\)|fristverlängerung|um (weitere )?zwei (weitere )?monate"),
    ("no_data", r"(do not|don't|did not|could not|cannot|were unable to) (hold|have|find|locate|identify) any (personal )?"
                r"(data|information|records?)|no (personal )?(data|information|records?) (about|relating to|associated with|"
                r"linked to|matching) you|no (personal )?(data|information|records?|profiles?) (linked|associated|connected|matching) "
                r"(to |with )?(the|your|this) (e-?mail|address|phone)|keine (personenbezogenen )?daten"),
    # a form is required only when they say e-mail will not do
    ("use_form", r"(must|have to|need to) (use|submit|fill (in|out)|complete) (the|our|this) .{0,40}(form|portal)|"
                 r"(does|do) not (respond|reply) to .{0,80}(at|via|by|through) this e-?mail|designated (method|channel)|"
                 r"(only|exclusively) (accept|process|handle)s? requests? .{0,40}(form|portal)|"
                 r"(do not|don't|cannot|can't) (accept|process) (requests? (by|via) )?e-?mail|"
                 r"(must|has to|have to|needs? to) be (submitted|made|sent) .{0,60}(through|via|using) .{0,40}"
                 r"(form|portal|preferences|privacy cent(er|re))|not a designated channel|nur über (unser|das) .{0,30}formular"),
    ("data_received", r"(attached|enclosed|please find) .{0,40}(copy|export|data|report|file)|your data (export|report)|"
                      r"im anhang .{0,40}(kopie|daten|auskunft)"),
    ("acknowledged", r"(we have |we've )?receiv(ed|ing) your (email|e-mail|request|message|inquiry|enquiry)|acknowledg|"
                     r"thank(s| you) for (your (message|e-?mail|request|inquiry|enquiry)|reaching out|contacting|getting in touch)|"
                     r"forwarded to the (appropriate|relevant|responsible|privacy) team|"
                     r"(requests? )?(are|is|will be) (usually |generally )?(processed|answered|handled) within|"
                     r"danke für ihre (nachricht|anfrage|e-mail)|(werden|wird) .{0,30}innerhalb .{0,30}bearbeitet|"
                     r"(eingang|erhalt) (ihrer|deiner) (anfrage|e-mail|nachricht)|haben ihre (anfrage|e-mail|nachricht) erhalten"),
    ("use_form", r"(submit|use|fill (in|out)|complete) (the|our) .{0,40}(form|portal|privacy cent(er|re))|"
                 r"please (use|submit) .{0,40}form"),
]
# Sentences that say something is NOT needed or only might be ("no need to use our form",
# "if we need more information..."): they never count as a demand.
NOT_A_DEMAND = re.compile(
    r"\b(no need|not (a )?requirement|not required|optional|do(es)? not (need|have) to|don'?t (need|have) to|"
    r"if (we|you) (need|require|wish|would like|prefer)|may need|nicht (erforderlich|notwendig|nötig)|"
    r"(müssen|brauchen) .{0,40}nicht)\b", re.I)
DEMANDS = ("id_requested", "extended", "use_form")

QUOTE_HEADER = re.compile(
    r"^\s*(on .{5,200}wrote:|am .{5,200}schrieb[^\n]{0,120}:|-{2,} ?(original message|ursprüngliche nachricht|"
    r"forwarded message) ?-{2,}|(from|von): [^\n]+\n\s*(sent|gesendet|date|datum): )", re.I | re.M)


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", s).strip().lower()


def their_words(text: str, letter: str = "") -> str:
    """The reply without quoted text and without lines copied from our own letter."""
    m = QUOTE_HEADER.search(text)
    if m:
        text = text[:m.start()]
    ours = _norm(letter)
    kept = []
    for line in text.splitlines():
        if line.lstrip().startswith(">"):
            continue
        n = _norm(line)
        if ours and len(n) >= 25 and n in ours:
            continue
        kept.append(line)
    return "\n".join(kept)


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?;])\s+|\n\s*\n|\n(?=\s*[-*•\d])", text) if s.strip()]


def classify(text: str, has_attachment: bool, letter: str = "") -> str:
    sentences = _sentences(their_words(_plain(text), letter).lower())
    for category, pattern in RULES:
        usable = [s for s in sentences if not (category in DEMANDS and NOT_A_DEMAND.search(s))]
        if any(re.search(pattern, s) for s in usable):
            if has_attachment and category in ("acknowledged", "use_form"):
                return "data_received"
            return category
    return "data_received" if has_attachment else "other"


THEIR_REF = re.compile(
    r"(?:\b(?:ticket|case|request|reference|ref|incident|inquiry|enquiry|anfrage|vorgang)"
    r"(?:\s*(?:number|no\.?|id|nummer|nr\.?))?\s*(?:is\s*)?[:#]\s*#?|\[#|(?<![\w&])#)([A-Za-z0-9][A-Za-z0-9-]{3,30})", re.I)


def their_ref(text: str) -> str | None:
    """The company's ticket or case number, if the reply gives one (it must contain a digit)."""
    for m in THEIR_REF.finditer(_plain(text)):
        value = m.group(1)
        if not re.search(r"\d", value):
            continue
        if m.group(0).lstrip().startswith("#") and re.fullmatch(r"[0-9a-fA-F]{3}|[0-9a-fA-F]{6}", value):
            continue  # a colour code like #414141, not a ticket
        return value
    return None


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
    return _plain("\n".join(plain) if plain else "\n".join(rich))


def _plain(text: str) -> str:
    """Text without HTML: some senders put HTML (and CSS) even in the text/plain part."""
    if re.search(r"<(html|body|p|div|table|br)\b", text, re.I):
        text = re.sub(r"<(style|script|head)\b.*?</\1>", " ", text, flags=re.I | re.S)
        text = re.sub(r"<br\s*/?>|</p>|</div>|</tr>", "\n", text, flags=re.I)
        text = re.sub(r"<[^>]+>", " ", text)
    return html.unescape(text)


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
    ref: str | None = None  # the company's ticket or case number
    llm: str | None = None  # the local model's suggestion (category and reason)
    llm_category: str | None = None

    @property
    def disputed(self) -> bool:
        """The local model read the reply differently from the phrase rules."""
        return self.llm_category is not None and self.llm_category != self.category


def collect(t: tracker.Tracker, token: str, today: date, api_get=gmail.api_get,
            responses: Path = RESPONSES, llm_cfg: dict | None = None, llm_classify=None) -> list[Reply]:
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
            r = _save(t, req, broker.id, gid, token, api_get, responses, _letter(req))
            if llm_cfg:  # every reply: the rules can match a polite phrase and miss the point
                r.llm_category, r.llm = _ask_model(t, r, _letter(req), llm_cfg, llm_classify)
            new.append(r)
    for r in new:
        allowed_from = AUTO.get(r.category)
        current = t.latest(r.broker_id, _kind_of(t, r))
        if allowed_from and current and current.status in allowed_from and not r.disputed:
            current = t.mark(r.broker_id, r.category, r.received, kind=current.kind, note=f"whmd inbox: {r.subject[:80]}")
            r.marked = r.category
        r.current = current.status if current else None
    return new


def _kind_of(t: tracker.Tracker, r: Reply) -> str:
    return t.request_of_message(r.gmail_id)


def _ask_model(t, r: Reply, letter: str, cfg: dict, llm_classify=None) -> tuple[str | None, str]:
    """The local model's category (None if it failed) and suggestion text, recorded with the
    message; never applied."""
    from . import llm
    text = their_words(_plain((r.folder / "message.txt").read_text(encoding="utf-8").partition("\n\n")[2]), letter)
    category = None
    try:
        category, reason = (llm_classify or llm.classify)(cfg, r.subject + "\n\n" + text)
        suggestion = f"{category} ({reason})" if reason else category
    except llm.LLMError as e:
        suggestion = f"no suggestion: {e}"
    t.db.execute("UPDATE messages SET llm_suggestion = ? WHERE gmail_id = ?", (suggestion, r.gmail_id))
    t.db.commit()
    return category, suggestion


def _letter(req) -> str:
    """Our letter's text, so that lines quoted from it are not read as the company's words."""
    if req.letter_path:
        path = registry.ROOT / req.letter_path
        if path.exists():
            return path.read_text(encoding="utf-8")
    return ""


def _save(t, req, broker_id, gid, token, api_get, responses, letter="") -> Reply:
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
    category = classify(headers.get("subject", "") + "\n\n" + text, bool(saved), letter)
    ref = their_ref(headers.get("subject", "") + "\n" + their_words(text, letter))
    t.add_message(gid, req.id, received, headers.get("from", ""), headers.get("subject", ""), category,
                  str(folder.relative_to(registry.ROOT)) if folder.is_relative_to(registry.ROOT) else str(folder), ref)
    return Reply(broker_id, gid, received, headers.get("from", ""), headers.get("subject", ""), category, folder,
                 saved, ref=ref)
