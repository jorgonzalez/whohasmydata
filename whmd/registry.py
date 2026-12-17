"""The list of contact-data companies and how to reach their privacy teams (brokers/registry.json)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "brokers" / "registry.json"

REQUIRED = ("id", "name", "priority")


@dataclass
class Broker:
    id: str
    name: str
    priority: int
    privacy_email: str | None = None
    web_form: str | None = None
    legal_entity: str | None = None
    country: str | None = None
    address: str | None = None
    request_language: str = "en"
    contact_confidence: str = "not found yet"
    parent: str | None = None
    notes: str = ""
    how_to: str = ""
    experience: list[str] = field(default_factory=list)
    sources: list[str] = field(default_factory=list)
    reply_domains: list[str] = field(default_factory=list)

    @property
    def domains(self) -> list[str]:
        """Domains this company's replies come from: reply_domains, else its privacy e-mail's domain."""
        if self.reply_domains:
            return list(self.reply_domains)
        return [self.privacy_email.rsplit("@", 1)[1].lower()] if self.privacy_email else []

    @property
    def contactable(self) -> bool:
        """True if there is a channel to send a request through."""
        return bool(self.privacy_email or self.web_form)

    @property
    def channel(self) -> str:
        if self.privacy_email:
            return f"e-mail {self.privacy_email}"
        if self.web_form:
            return f"web form {self.web_form}"
        return "no contact yet"


def validate(data: dict) -> list[str]:
    """Problems in a registry document; empty if it is fine."""
    problems = []
    seen = set()
    known_fields = set(Broker.__dataclass_fields__)
    for i, b in enumerate(data.get("brokers", [])):
        where = b.get("id", f"#{i}")
        for key in REQUIRED:
            if key not in b:
                problems.append(f"{where}: missing {key}")
        if b.get("id") in seen:
            problems.append(f"{where}: duplicate id")
        seen.add(b.get("id"))
        for key in b:
            if key not in known_fields:
                problems.append(f"{where}: unknown field {key}")
        if b.get("priority") not in (1, 2, 3, 4):
            problems.append(f"{where}: priority must be 1-4")
        for domain in b.get("reply_domains", []):
            if not re.fullmatch(r"[a-z0-9-]+(\.[a-z0-9-]+)+", domain):
                problems.append(f"{where}: bad reply domain {domain}")
        email = b.get("privacy_email")
        if email and ("@" not in email or " " in email):
            problems.append(f"{where}: bad e-mail {email}")
        form = b.get("web_form")
        if form and not form.startswith("https://"):
            problems.append(f"{where}: web form must be an https URL")
    ids = {b.get("id") for b in data.get("brokers", [])}
    for b in data.get("brokers", []):
        if b.get("parent") and b["parent"] not in ids:
            problems.append(f"{b['id']}: parent {b['parent']} is not in the registry")
    return problems


def load(path: Path = REGISTRY) -> list[Broker]:
    data = json.loads(path.read_text())
    problems = validate(data)
    if problems:
        raise ValueError("Invalid registry: " + "; ".join(problems))
    brokers = [Broker(**b) for b in data["brokers"]]
    return sorted(brokers, key=lambda b: (b.priority, b.name.lower()))


def get(broker_id: str, path: Path = REGISTRY) -> Broker:
    for b in load(path):
        if b.id == broker_id:
            return b
    raise KeyError(f"No company with id '{broker_id}' in {path.name}")
