"""Write request letters from templates/ into private/outbox/."""
from __future__ import annotations

from datetime import date
from pathlib import Path
from string import Template

from . import profile as profile_mod
from .registry import Broker

ROOT = Path(__file__).resolve().parent.parent
TEMPLATES = ROOT / "templates"
OUTBOX = ROOT / "private" / "outbox"

# EU/EEA countries: companies here are under the GDPR directly (Art. 3(1)).
EEA = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU", "IE", "IT", "LV",
       "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES", "SE", "IS", "LI", "NO"}

SCOPE_LINE = {
    "en": (" I live in Germany. Because you offer services that process data about people in "
           "the EU and monitor their professional profiles, the GDPR applies to you (Art. 3(2) GDPR)."),
    "de": (" Ich wohne in Deutschland. Da Sie Daten über Personen in der EU verarbeiten und deren "
           "berufliche Profile beobachten, gilt für Sie die DSGVO (Art. 3 Abs. 2 DSGVO)."),
}


def render(kind: str, broker: Broker, profile: dict) -> tuple[str, str]:
    """(subject, body) of a letter of this kind to this company."""
    lang = broker.request_language if (TEMPLATES / f"{kind}.{broker.request_language}.txt").exists() else "en"
    text = (TEMPLATES / f"{kind}.{lang}.txt").read_text()
    in_eea = broker.country in EEA
    filled = Template(text).substitute(
        full_name=profile["full_name"],
        send_from=profile_mod.send_from(profile),
        identifiers="\n".join(profile_mod.identifier_lines(profile, lang)),
        scope_line="" if in_eea else SCOPE_LINE[lang],
    )
    first, _, body = filled.partition("\n")
    if not first.startswith("Subject: "):
        raise ValueError(f"template {kind}.{lang}.txt must start with a 'Subject: ' line")
    return first[len("Subject: "):], body.lstrip("\n")


def write_draft(kind: str, broker: Broker, profile: dict, today: date, outbox: Path = OUTBOX) -> Path:
    """Write the letter to the outbox, with the channel to send it through on top."""
    subject, body = render(kind, broker, profile)
    outbox.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = outbox / f"{today.isoformat()}-{broker.id}-{kind}.txt"
    header = [f"From: {profile_mod.send_from(profile)}"]
    if broker.privacy_email:
        header.append(f"To: {broker.privacy_email}")
    if broker.web_form:
        header.append(f"Web form: {broker.web_form}" + ("" if broker.privacy_email else " (paste the text below)"))
    header.append(f"Subject: {subject}")
    path.write_text("\n".join(header) + "\n\n" + body)
    path.chmod(0o600)
    return path


def read_draft(path: Path) -> tuple[dict, str]:
    """(headers, body) of a letter written by write_draft."""
    text = path.read_text(encoding="utf-8")
    head, _, body = text.partition("\n\n")
    headers = {}
    for line in head.splitlines():
        key, _, value = line.partition(": ")
        headers[key] = value
    return headers, body


def reflow(body: str) -> str:
    """Join the template's hard-wrapped lines into paragraphs, keeping lists and the signature.

    E-mail clients wrap text themselves; fixed line breaks look ragged in proportional fonts.
    """
    import re
    out = []
    for para in body.strip("\n").split("\n\n"):
        lines = para.split("\n")
        if lines[0].startswith("- ") or para.startswith(("Kind regards", "Mit freundlichen")):
            out.append(para)  # identifier list (one per line) and signature
        elif re.match(r"\d\. ", para):
            items = re.split(r"\n(?=\d\. )", para)
            out.append("\n".join(re.sub(r"\n\s+", " ", item) for item in items))
        else:
            out.append(re.sub(r"\s*\n\s*", " ", para))
    return "\n\n".join(out) + "\n"
