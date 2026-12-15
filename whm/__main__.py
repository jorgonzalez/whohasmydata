"""Command line: python3 -m whm <command>."""
from __future__ import annotations

import argparse
import sys

from . import __version__, registry


def cmd_brokers(args) -> int:
    for b in registry.load():
        if args.priority and b.priority > args.priority:
            continue
        print(f"{b.priority}  {b.id:<15} {b.name:<40} {b.channel}  [{b.contact_confidence}]")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="whm", description="Who has my data: GDPR requests to contact-data companies.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("brokers", help="list the companies and how to contact them")
    p.add_argument("--priority", type=int, help="only show priority 1..N")
    p.set_defaults(func=cmd_brokers)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (KeyError, ValueError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
