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
           "linkedin": "LinkedIn", "former": "Former employer", "now": "Current employer"},
    "de": {"name": "Name", "also": "auch geschrieben", "email": "E-Mail", "phone": "Telefon",
           "linkedin": "LinkedIn", "former": "Früherer Arbeitgeber", "now": "Aktueller Arbeitgeber"},
}


# German form of address for the English titles; titles not listed are used as written.
TITLE_DE = {"mr": "Herr", "mr.": "Herr", "ms": "Frau", "ms.": "Frau", "mrs": "Frau", "mrs.": "Frau",
            "miss": "Frau", "mx": "", "mx.": ""}


def title(profile: dict, lang: str = "en") -> str:
    """The form of address (Mr, Ms, Dr...) in the letter's language, or ''."""
    t = (profile.get("title") or "").strip()
    if lang == "de":
        return TITLE_DE.get(t.lower(), t)
    return t


def display_name(profile: dict, lang: str = "en") -> str:
    t = title(profile, lang)
    return f"{t} {profile['full_name']}" if t else profile["full_name"]


class ProfileError(Exception):
    pass


def leftover_samples(data: dict, example: dict) -> list[str]:
    """Fields that go into letters but still hold a value copied from the example profile."""
    found = []

    def check(where: str, value, sample_values: set) -> None:
        if isinstance(value, str) and value and value in sample_values:
            found.append(where)

    for key in ("full_name", "linkedin_url"):
        check(key, data.get(key), {example.get(key)})
    samples = set(example.get("name_variants", []))
    for i, v in enumerate(data.get("name_variants", [])):
        check(f"name_variants[{i}]", v, samples)
    for group, fields in (("emails", ("address",)), ("phones", ("number",)),
                          ("employers", ("company", "job_title")), ("extra_identifiers", ("value",))):
        for field in fields:
            samples = {item.get(field) for item in example.get(group, [])}
            for i, item in enumerate(data.get(group, [])):
                check(f"{group}[{i}].{field}", item.get(field), samples)
    return found


def load(path: Path = PROFILE, example: Path = EXAMPLE) -> dict:
    if not path.exists():
        raise ProfileError(f"{path} not found: copy {example.name} there and fill it in")
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError as e:
        raise ProfileError(f"{path.name} is not valid JSON (line {e.lineno}, column {e.colno}): {e.msg}")
    if example.exists():
        if data.get("full_name") == json.loads(example.read_text()).get("full_name"):
            raise ProfileError(f"{path.name} still has the sample name: fill in your own details first")
        leftovers = leftover_samples(data, json.loads(example.read_text()))
        if leftovers:
            raise ProfileError(f"{path.name} still has sample values in: {', '.join(leftovers)}. "
                               "Replace them, or empty them (\"\" or []) if they don't apply")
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
    lines = [f"- {w['name']}: {display_name(profile, lang)}"]
    variants = []
    for v in profile.get("name_variants", []):
        if v and v != profile["full_name"] and v not in variants:
            variants.append(v)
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
        lines.append(f"- {when}: {job['company']}{title}")
    for x in profile.get("extra_identifiers", []):
        if x.get("value") and x.get("share", False):
            lines.append(f"- {x['label']}: {x['value']}")
    return lines
