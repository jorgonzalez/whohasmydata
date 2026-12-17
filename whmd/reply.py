"""Answer a company inside the Gmail thread of a request (`whmd reply`).

The reply goes to the company's latest message in the request's thread, or, if it has
not answered yet, to the address our letter went to (a reminder). The recipient must be
on one of the company's domains, so a reply can never go anywhere else.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from email.utils import parseaddr

from . import gmail, inbox, registry


@dataclass
class Target:
    to: str
    subject: str
    thread_id: str
    in_reply_to: str | None
    references: str | None
    answering: str  # "their message of <date>" or "our letter"


def _headers(api_get, token, gid):
    meta = api_get(f"messages/{gid}", token, {"format": "metadata",
                                              "metadataHeaders": ["From", "Reply-To", "To", "Subject", "Message-ID",
                                                                  "References", "Date"]})
    return {h["name"].lower(): h["value"] for h in meta["payload"]["headers"]}


def target(t, req, broker: registry.Broker, token: str, api_get=gmail.api_get) -> Target:
    thread_id, our_id = t.gmail_ids(req.id)
    if not thread_id:
        raise ValueError(f"{broker.id}: this request has no Gmail thread (it was not sent with `whmd send`); "
                         "answer from your mail program instead")
    theirs = t.db.execute("SELECT gmail_id, received FROM messages WHERE request_id = ? ORDER BY received DESC, "
                          "rowid DESC LIMIT 1", (req.id,)).fetchone()
    if theirs:
        h = _headers(api_get, token, theirs[0])
        to = parseaddr(h.get("reply-to") or h.get("from", ""))[1]
        answering = f"their message of {theirs[1]}"
    elif our_id:
        h = _headers(api_get, token, our_id)
        to = parseaddr(h.get("to", ""))[1]
        answering = "our letter (no answer from them yet)"
    else:
        raise ValueError(f"{broker.id}: nothing to reply to in the thread")
    if not inbox.from_company(to, broker.domains):
        raise ValueError(f"{broker.id}: would reply to {to}, which is not on {', '.join(broker.domains) or 'any known domain'}"
                         "; add the domain to reply_domains in the registry if it is really theirs")
    subject = h.get("subject", "")
    if not re.match(r"(re|aw|antw)\s*:", subject, re.I):
        subject = "Re: " + subject
    return Target(to, subject, thread_id, h.get("message-id"), h.get("references"), answering)
