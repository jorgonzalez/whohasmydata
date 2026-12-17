"""Render brokers/registry.json as BROKERS.md, the readable list on GitHub."""
from __future__ import annotations

from pathlib import Path

from . import registry

PAGE = registry.ROOT / "BROKERS.md"

PRIORITY = {1: "confirmed to hold and sell private contact data", 2: "large databases and original sources",
            3: "smaller contact finders", 4: "caller-ID apps"}

DEFAULT_HOW_TO = ("Send the access request by e-mail (`python3 -m whmd draft {id}`), from the address "
                  "the company is likely to know you by.")


def _contact(b: registry.Broker) -> str:
    parts = []
    if b.privacy_email:
        parts.append(b.privacy_email)
    if b.web_form:
        parts.append(f"[web form]({b.web_form})")
    return " · ".join(parts) or "not found yet"


def render(brokers: list[registry.Broker] | None = None) -> str:
    brokers = brokers if brokers is not None else registry.load()
    out = [
        "# Contact-data companies and how to reach them",
        "",
        "<!-- Generated from brokers/registry.json by `python3 -m whmd brokers --markdown > BROKERS.md`."
        " Edit the registry, not this file. -->",
        "",
        "Companies that collect and sell B2B contact data (names, work and private e-mails, mobile numbers),",
        "how to send them a GDPR request, and what happened when someone did. **Always check the company's",
        "live privacy page before sending**: the *Contact from* column says where each address comes from.",
        "",
        "| Priority | Company | Privacy contact | Contact from |",
        "|---|---|---|---|",
    ]
    for b in brokers:
        out.append(f"| {b.priority} | [{b.name}](#{b.id}) | {_contact(b)} | {b.contact_confidence} |")
    out += ["", "Priority: " + "; ".join(f"{k} = {v}" for k, v in PRIORITY.items()) + ".", ""]

    for b in brokers:
        out += [f'<a id="{b.id}"></a>', f"## {b.name}", ""]
        facts = [("Legal entity", b.legal_entity), ("Country", b.country), ("Address", b.address),
                 ("Privacy e-mail", b.privacy_email), ("Web form", b.web_form),
                 ("Letter language", "German" if b.request_language == "de" else "English"),
                 ("Part of", b.parent)]
        out += [f"- **{k}:** {v}" for k, v in facts if v]
        out += ["", "**How to proceed:** " + (b.how_to or (DEFAULT_HOW_TO.format(id=b.id) if b.contactable
                                                         else "No privacy contact found yet."))]
        if b.notes:
            out += ["", f"**Notes:** {b.notes}"]
        if b.experience:
            out += ["", "**Experience:**", ""] + [f"- {e}" for e in b.experience]
        if b.sources:
            out += ["", "**Sources:** " + ", ".join(f"<{s}>" for s in b.sources)]
        out.append("")
    return "\n".join(out).rstrip("\n") + "\n"


def write(path: Path = PAGE) -> Path:
    path.write_text(render(), encoding="utf-8")
    return path
