#!/usr/bin/env python3
"""Check that every privacy e-mail address in brokers/registry.json can still receive mail.

For each address's domain it asks public DNS (DNS over HTTPS, no personal data involved):
- the domain must exist;
- it must have mail servers (MX records), or else an address record, which mail falls back to;
- a "null MX" (RFC 7505: the domain says it accepts no mail) counts as dead.
Exit code 1 if any address is dead, so the weekly workflow fails and its owner is told.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGISTRY = ROOT / "brokers" / "registry.json"
RESOLVERS = ("https://dns.google/resolve", "https://cloudflare-dns.com/dns-query")
MX, A, AAAA = 15, 1, 28


def ask(name: str, rtype: str) -> dict:
    """One DNS question; tries the next resolver if one fails."""
    last = None
    for base in RESOLVERS:
        url = f"{base}?{urllib.parse.urlencode({'name': name, 'type': rtype})}"
        req = urllib.request.Request(url, headers={"Accept": "application/dns-json", "User-Agent": "whohasmydata-check"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read())
        except (OSError, ValueError) as e:
            last = e
            time.sleep(1)
    raise RuntimeError(f"no resolver answered for {name} {rtype}: {last}")


def verdict(domain: str, ask=ask) -> tuple[bool | None, str]:
    """(True = can receive mail, False = dead, None = could not tell, reason)."""
    mx = ask(domain, "MX")
    status = mx.get("Status")
    if status == 3:
        return False, "domain does not exist"
    if status != 0:
        return None, f"DNS error (status {status})"
    hosts = [a.get("data", "").split()[-1].rstrip(".") for a in mx.get("Answer", []) if a.get("type") == MX]
    if hosts == [""] or hosts == ["."]:
        return False, "domain says it accepts no mail (null MX)"
    if hosts:
        return True, "mail servers: " + ", ".join(sorted(set(hosts))[:3])
    for rtype, code in (("A", A), ("AAAA", AAAA)):
        if any(a.get("type") == code for a in ask(domain, rtype).get("Answer", [])):
            return True, "no MX record; mail goes to its address record"
    return False, "no mail servers and no address record"


def main(registry: Path = REGISTRY) -> int:
    brokers = json.loads(registry.read_text(encoding="utf-8"))["brokers"]
    addresses = sorted({(b["privacy_email"], b["id"]) for b in brokers if b.get("privacy_email")})
    dead, unsure = [], []
    for address, broker_id in addresses:
        domain = address.rsplit("@", 1)[1].lower()
        try:
            ok, why = verdict(domain)
        except RuntimeError as e:
            ok, why = None, str(e)
        mark = {True: "ok  ", False: "DEAD", None: "??  "}[ok]
        print(f"{mark} {broker_id:<15} {address:<32} {why}")
        (dead if ok is False else unsure if ok is None else []).append(broker_id)
    print(f"\n{len(addresses)} addresses: {len(dead)} dead, {len(unsure)} could not be checked.")
    if dead:
        print("Dead: " + ", ".join(dead) + ". Find the company's current privacy contact on its own site "
              "and update brokers/registry.json.")
    return 1 if dead else 0


if __name__ == "__main__":
    sys.exit(main())
