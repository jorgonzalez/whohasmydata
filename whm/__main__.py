"""Command line: python3 -m whm <command>."""
from __future__ import annotations

import argparse
import sys
from datetime import date

from . import __version__, letters, profile, registry, tracker


def cmd_brokers(args) -> int:
    if args.markdown:
        from . import brokers_page
        sys.stdout.write(brokers_page.render())
        return 0
    for b in registry.load():
        if args.priority and b.priority > args.priority:
            continue
        print(f"{b.priority}  {b.id:<15} {b.name:<40} {b.channel}  [{b.contact_confidence}]")
    return 0


def _day(text: str | None) -> date:
    return date.fromisoformat(text) if text else date.today()


def cmd_status(args) -> int:
    today = _day(args.today)
    t = tracker.Tracker()
    try:
        rows = t.all()
        if not rows:
            print("No requests yet.")
            return 0
        for r in rows:
            flag = "  OVERDUE" if r.overdue(today) else ""
            sent = r.sent_on.isoformat() if r.sent_on else "-"
            due = r.due_on.isoformat() if r.due_on else "-"
            print(f"{r.broker_id:<15} {r.kind:<9} {r.status:<15} sent {sent:<10}  due {due:<10}{flag}")
            if args.history:
                for on, status, note in t.events(r.id):
                    print(f"    {on}  {status}{'  - ' + note if note else ''}")
    finally:
        t.close()
    return 0


def cmd_mark(args) -> int:
    registry.get(args.broker)  # fail early on a typo
    t = tracker.Tracker()
    try:
        r = t.mark(args.broker, args.status, _day(args.date), kind=args.kind, note=args.note)
    finally:
        t.close()
    due = f", due {r.due_on}" if r.due_on else ""
    print(f"{r.broker_id} {r.kind}: {r.status}{due}")
    return 0


def cmd_draft(args) -> int:
    broker = registry.get(args.broker)
    if not broker.contactable:
        raise ValueError(f"{broker.name} has no privacy contact in the registry yet")
    me = profile.load()
    today = _day(args.date)
    t = tracker.Tracker()
    try:
        latest = t.latest(broker.id, args.kind)
        redraft = latest is not None and latest.status == "drafted"
        if latest and not redraft and latest.status not in tracker.FINISHED:
            raise ValueError(f"{broker.id} already has an open {args.kind} request (status {latest.status})")
        if redraft and latest.letter_path:
            (letters.ROOT / latest.letter_path).unlink(missing_ok=True)
        path = letters.write_draft(args.kind, broker, me, today)
        if redraft:
            t.set_letter(latest.id, str(path.relative_to(letters.ROOT)))
        else:
            t.create(broker.id, args.kind, broker.channel, str(path.relative_to(letters.ROOT)), today)
    finally:
        t.close()
    print(f"{'Redrafted' if redraft else 'Drafted'} {path.relative_to(letters.ROOT)} ({broker.channel}, contact from {broker.contact_confidence})")
    if broker.notes:
        print(f"Note: {broker.notes}")
    print(f"Check it, send it, then run: python3 -m whm mark {broker.id} sent")
    return 0


def cmd_send(args) -> int:
    """Send drafted letters through Gmail. Without --confirm it only shows what it would send."""
    from . import gmail
    me = profile.load()
    sender = profile.send_from(me)
    t = tracker.Tracker()
    try:
        plan = []
        for broker_id in args.brokers:
            broker = registry.get(broker_id)
            req = t.latest(broker.id, args.kind)
            if req is None or req.status != "drafted" or not req.letter_path:
                raise ValueError(f"{broker.id}: no drafted {args.kind} letter (run `whm draft {broker.id}` first)")
            headers, body = letters.read_draft(letters.ROOT / req.letter_path)
            if not headers.get("To"):
                raise ValueError(f"{broker.id}: no e-mail address, only a web form; fill the form by hand")
            if headers.get("From") != sender:
                raise ValueError(f"{broker.id}: letter is from {headers.get('From')}, profile sends from {sender}; redraft it")
            plan.append((broker, req, headers, letters.reflow(body)))

        if not args.confirm:
            for broker, req, headers, body in plan:
                print(f"--- would send to {broker.name}: {headers['To']}\nFrom: {headers['From']}\n"
                      f"Subject: {headers['Subject']}\n\n{body}")
            print(f"Nothing sent. Run again with --confirm to send {len(plan)} letter(s).")
            return 0

        allowed = gmail.check()["send_as"]
        if sender not in allowed:
            raise ValueError(f"the connected Gmail account cannot send as {sender} (it can: {', '.join(allowed)})")
        today = date.today()
        for broker, req, headers, body in plan:
            result = gmail.send(sender, headers["To"], headers["Subject"], body)
            t.set_gmail(req.id, result["threadId"], result["id"])
            t.mark(broker.id, "sent", today, kind=args.kind, note=f"Sent via Gmail API to {headers['To']}")
            print(f"Sent to {broker.name} ({headers['To']}), due {tracker.add_months(today, 1)}")
    finally:
        t.close()
    return 0


def cmd_reply(args) -> int:
    """Answer a company in the request's Gmail thread. Without --confirm it only shows the reply."""
    from pathlib import Path
    from . import gmail, reply
    me = profile.load()
    sender = profile.send_from(me)
    broker = registry.get(args.broker)
    body_path = Path(args.text)
    if letters.ROOT / "private" not in body_path.resolve().parents:
        raise ValueError("keep the reply text inside private/ (it is personal), e.g. private/outbox/")
    body = body_path.read_text(encoding="utf-8").strip() + "\n"
    t = tracker.Tracker()
    try:
        req = t.latest(broker.id, args.kind)
        if req is None or req.sent_on is None:
            raise ValueError(f"{broker.id}: no sent {args.kind} request to reply to")
        token = gmail.access_token()
        to = reply.target(t, req, broker, token)
        print(f"--- {'sending' if args.confirm else 'would send'} to {broker.name}: {to.to}\nFrom: {sender}\n"
              f"Subject: {to.subject}\nIn the thread of the {args.kind} request, answering {to.answering}\n\n{body}")
        if not args.confirm:
            print("Nothing sent. Run again with --confirm to send it.")
            return 0
        if sender not in gmail.check(token=token)["send_as"]:
            raise ValueError(f"the connected Gmail account cannot send as {sender}")
        gmail.send(sender, to.to, to.subject, body, token=token, thread_id=to.thread_id,
                   in_reply_to=to.in_reply_to, references=to.references)
        t.db.execute("INSERT INTO events (request_id, on_date, status, note) VALUES (?, ?, ?, ?)",
                     (req.id, date.today().isoformat(), req.status, f"Replied to {to.to}: {args.note or body_path.name}"))
        t.db.commit()
        print(f"Sent. The request stays '{req.status}', due {req.due_on}.")
    finally:
        t.close()
    return 0


def cmd_inbox(args) -> int:
    """Collect replies to open requests: only the request threads and mail from the companies' domains."""
    from . import gmail, inbox
    t = tracker.Tracker()
    try:
        replies = inbox.collect(t, gmail.access_token(), date.today())
    finally:
        t.close()
    if not replies:
        print("No new replies.")
    for r in replies:
        files = f", attachments: {', '.join(r.attachments)}" if r.attachments else ""
        files += f", their reference: {r.ref}" if r.ref else ""
        action = f"marked {r.marked}" if r.marked else (
            f"request already {r.current}" if r.category == r.current else
            "nothing to do" if r.category == "other" else f"looks like '{r.category}': read it, then `whm mark {r.broker_id} {r.category}`"
            if r.category in tracker.STATUSES else f"looks like '{r.category}': read it and decide")
        print(f"{r.received}  {r.broker_id:<12} {r.subject[:60]}\n    saved in {r.folder.relative_to(letters.ROOT) if r.folder.is_relative_to(letters.ROOT) else r.folder}{files}\n    {action}")
    return 0


def cmd_gmail(args) -> int:
    from . import gmail
    if args.action == "connect":
        gmail.connect()
        print("Connected. Token saved in private/gmail_token.json.")
    info = gmail.check()
    print(f"Gmail account: {info['account']}")
    print("Can send as: " + ", ".join(a for a in info["send_as"] if a))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="whm", description="Who has my data: GDPR requests to contact-data companies.")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("brokers", help="list the companies and how to contact them")
    p.add_argument("--priority", type=int, help="only show priority 1..N")
    p.add_argument("--markdown", action="store_true", help="print the BROKERS.md page")
    p.set_defaults(func=cmd_brokers)

    p = sub.add_parser("status", help="show every request, its deadline and whether it is overdue")
    p.add_argument("--history", action="store_true", help="also show each status change")
    p.add_argument("--today", help="pretend today is YYYY-MM-DD")
    p.set_defaults(func=cmd_status)

    p = sub.add_parser("mark", help="record a new status for a company's latest request")
    p.add_argument("broker", help="company id, see `whm brokers`")
    p.add_argument("status", choices=list(tracker.STATUSES))
    p.add_argument("--kind", choices=tracker.KINDS, default="access")
    p.add_argument("--date", help="when it happened, YYYY-MM-DD (default today)")
    p.add_argument("--note", default="", help="short note, e.g. what the company said")
    p.set_defaults(func=cmd_mark)

    p = sub.add_parser("draft", help="write a request letter to private/outbox/ and track it")
    p.add_argument("broker", help="company id, see `whm brokers`")
    p.add_argument("--kind", choices=["access"], default="access")
    p.add_argument("--date", help="date of the letter, YYYY-MM-DD (default today)")
    p.set_defaults(func=cmd_draft)

    p = sub.add_parser("send", help="send drafted letters through Gmail (shows them unless --confirm)")
    p.add_argument("brokers", nargs="+", help="company ids, see `whm brokers`")
    p.add_argument("--kind", choices=tracker.KINDS, default="access")
    p.add_argument("--confirm", action="store_true", help="really send; without it nothing is sent")
    p.set_defaults(func=cmd_send)

    p = sub.add_parser("reply", help="answer a company in the request's Gmail thread (shows it unless --confirm)")
    p.add_argument("broker", help="company id, see `whm brokers`")
    p.add_argument("text", help="file with the reply text, kept in private/ (e.g. private/outbox/...)")
    p.add_argument("--kind", choices=tracker.KINDS, default="access")
    p.add_argument("--note", default="", help="short note for the request's history")
    p.add_argument("--confirm", action="store_true", help="really send; without it nothing is sent")
    p.set_defaults(func=cmd_reply)

    p = sub.add_parser("inbox", help="collect the companies' replies from Gmail (only their threads and domains)")
    p.set_defaults(func=cmd_inbox)

    p = sub.add_parser("gmail", help="connect to Gmail (once) or check the connection")
    p.add_argument("action", choices=["connect", "check"])
    p.set_defaults(func=cmd_gmail)
    return parser


def main(argv: list[str] | None = None) -> int:
    from .gmail import GmailError
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except (KeyError, ValueError, profile.ProfileError, GmailError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
