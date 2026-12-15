"""Your personal details, read from the git-ignored private/profile.json."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / "private" / "profile.json"
EXAMPLE = ROOT / "examples" / "profile.example.json"

KIND_LABELS = {
    "en": {"personal": "", "former_work": " (former work address, no longer in use)",
           "work": " (work)", "private_mobile": " (private mobile)", "mobile": " (mobile)",
           "landline": " (landline)"},
    "de": {"personal": "", "former_work": " (frühere berufliche Adresse, nicht mehr in Gebrauch)",
           "work": " (beruflich)", "private_mobile": " (private Mobilnummer)", "mobile": " (Mobilnummer)",
           "landline": " (Festnetz)"},
}
WORDS = {
    "en": {"name": "Name", "also": "also written", "email": "E-mail", "phone": "Phone",
           "linkedin": "LinkedIn", "employer": "Employer", "former": "former employer", "now": "today"},
    "de": {"name": "Name", "also": "auch geschrieben", "email": "E-Mail", "phone": "Telefon",
           "linkedin": "LinkedIn", "employer": "Arbeitgeber", "former": "früherer Arbeitgeber", "now": "aktuell"},
}


class ProfileError(Exception):
    pass


def load(path: Path = PROFILE, example: Path = EXAMPLE) -> dict:
    if not path.exists():
        raise ProfileError(f"{path} not found: copy {example.name} there and fill it in")
    data = json.loads(path.read_text())
    if example.exists() and data.get("full_name") == json.loads(example.read_text()).get("full_name"):
        raise ProfileError(f"{path.name} still has the sample name: fill in your own details first")
    if not data.get("full_name"):
        raise ProfileError("full_name is empty")
    if not send_from(data):
        raise ProfileError('no e-mail has "send_from": true')
    return data


def send_from(profile: dict) -> str | None:
    for e in profile.get("emails", []):
        if e.get("send_from") and e.get("address"):
            return e["address"]
    return None


def identifier_lines(profile: dict, lang: str = "en") -> list[str]:
    """The identifiers a company may use to find you; only those with share != false."""
    labels, w = KIND_LABELS.get(lang, KIND_LABELS["en"]), WORDS.get(lang, WORDS["en"])
    lines = [f"- {w['name']}: {profile['full_name']}"]
    variants = [v for v in profile.get("name_variants", []) if v]
    if variants:
        lines[0] += f" ({w['also']}: {', '.join(variants)})"
    for e in profile.get("emails", []):
        if e.get("address") and e.get("share", True):
            lines.append(f"- {w['email']}: {e['address']}{labels.get(e.get('kind'), '')}")
    for p in profile.get("phones", []):
        if p.get("number") and p.get("share", True):
            lines.append(f"- {w['phone']}: {p['number']}{labels.get(p.get('kind'), '')}")
    if profile.get("linkedin_url"):
        lines.append(f"- {w['linkedin']}: {profile['linkedin_url']}")
    for job in profile.get("employers", []):
        if not job.get("company"):
            continue
        when = w["now"] if not job.get("to") else w["former"]
        title = f", {job['job_title']}" if job.get("job_title") else ""
        lines.append(f"- {w['employer']} ({when}): {job['company']}{title}")
    for x in profile.get("extra_identifiers", []):
        if x.get("value") and x.get("share", False):
            lines.append(f"- {x['label']}: {x['value']}")
    return lines
