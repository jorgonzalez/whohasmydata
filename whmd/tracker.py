"""Status of every request, kept in private/requests.sqlite.

A request is one letter to one company: an access request (Art. 15 GDPR), an
erasure request (Art. 17) or an objection (Art. 21). Each status change is kept
as an event, so the history of a request can be shown to an authority later.
"""
from __future__ import annotations

import calendar
import sqlite3
from dataclasses import dataclass
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DB = ROOT / "private" / "requests.sqlite"

KINDS = ("access", "erasure", "objection")

STATUSES = {
    "drafted": "letter written, not sent yet",
    "sent": "sent; the one-month deadline runs from here",
    "acknowledged": "company confirmed it received the request",
    "id_requested": "company asks for proof of identity (the deadline waits until you answer)",
    "extended": "company extended the deadline by two months (Art. 12(3))",
    "data_received": "company sent the data (access) - read it in private/responses/",
    "no_data": "company says it holds no data on you",
    "erased": "company confirmed deletion (erasure)",
    "refused": "company refused",
    "complaint_filed": "complaint sent to the data protection authority",
    "closed": "nothing more to do",
}

# Statuses where we are waiting for the company and its deadline matters.
WAITING = ("sent", "acknowledged", "extended")
FINISHED = ("data_received", "no_data", "erased", "refused", "complaint_filed", "closed")


def add_months(d: date, months: int) -> date:
    """Same day `months` later, clamped to the end of a shorter month (31 Jan + 1 = 28/29 Feb)."""
    month_index = d.month - 1 + months
    year, month = d.year + month_index // 12, month_index % 12 + 1
    return date(year, month, min(d.day, calendar.monthrange(year, month)[1]))


@dataclass
class Request:
    id: int
    broker_id: str
    kind: str
    status: str
    created: date
    sent_on: date | None
    due_on: date | None
    channel: str
    letter_path: str | None

    def overdue(self, today: date) -> bool:
        return self.status in WAITING and self.due_on is not None and today > self.due_on


SCHEMA = """
CREATE TABLE IF NOT EXISTS requests (
    id INTEGER PRIMARY KEY,
    broker_id TEXT NOT NULL,
    kind TEXT NOT NULL,
    status TEXT NOT NULL,
    created TEXT NOT NULL,
    sent_on TEXT,
    due_on TEXT,
    channel TEXT NOT NULL DEFAULT '',
    letter_path TEXT
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    request_id INTEGER NOT NULL REFERENCES requests(id),
    on_date TEXT NOT NULL,
    status TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT ''
);
"""


class Tracker:
    def __init__(self, path: Path = DB):
        path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.db = sqlite3.connect(str(path))
        self.db.executescript(SCHEMA)
        # columns added after the first release: add them to existing databases
        have = {row[1] for row in self.db.execute("PRAGMA table_info(requests)")}
        self.db.execute("""CREATE TABLE IF NOT EXISTS messages (
            gmail_id TEXT PRIMARY KEY, request_id INTEGER REFERENCES requests(id), received TEXT,
            sender TEXT, subject TEXT, category TEXT, saved_in TEXT, their_ref TEXT)""")
        have_m = {row[1] for row in self.db.execute("PRAGMA table_info(messages)")}
        for column in ("their_ref", "llm_suggestion"):
            if column not in have_m:
                self.db.execute(f"ALTER TABLE messages ADD COLUMN {column} TEXT")
        for column in ("gmail_thread_id", "gmail_message_id"):
            if column not in have:
                self.db.execute(f"ALTER TABLE requests ADD COLUMN {column} TEXT")
        self.db.commit()

    def close(self) -> None:
        self.db.close()

    # --- reading -----------------------------------------------------------------
    def _row(self, row) -> Request:
        def d(s):
            return date.fromisoformat(s) if s else None
        return Request(row[0], row[1], row[2], row[3], d(row[4]), d(row[5]), d(row[6]), row[7], row[8])

    _COLUMNS = "id, broker_id, kind, status, created, sent_on, due_on, channel, letter_path"

    def all(self) -> list[Request]:
        rows = self.db.execute(f"SELECT {self._COLUMNS} FROM requests ORDER BY broker_id, id")
        return [self._row(r) for r in rows]

    def latest(self, broker_id: str, kind: str = "access") -> Request | None:
        row = self.db.execute(
            f"SELECT {self._COLUMNS} FROM requests WHERE broker_id = ? AND kind = ? ORDER BY id DESC LIMIT 1",
            (broker_id, kind)).fetchone()
        return self._row(row) if row else None

    def events(self, request_id: int) -> list[tuple[date, str, str]]:
        rows = self.db.execute("SELECT on_date, status, note FROM events WHERE request_id = ? ORDER BY id",
                               (request_id,))
        return [(date.fromisoformat(r[0]), r[1], r[2]) for r in rows]

    def overdue(self, today: date) -> list[Request]:
        return [r for r in self.all() if r.overdue(today)]

    # --- writing -----------------------------------------------------------------
    def create(self, broker_id: str, kind: str, channel: str, letter_path: str | None,
               today: date) -> Request:
        if kind not in KINDS:
            raise ValueError(f"kind must be one of {', '.join(KINDS)}")
        open_one = self.latest(broker_id, kind)
        if open_one and open_one.status not in FINISHED:
            raise ValueError(f"{broker_id} already has an open {kind} request (status {open_one.status})")
        cur = self.db.execute(
            "INSERT INTO requests (broker_id, kind, status, created, channel, letter_path) VALUES (?, ?, 'drafted', ?, ?, ?)",
            (broker_id, kind, today.isoformat(), channel, letter_path))
        self.db.execute("INSERT INTO events (request_id, on_date, status, note) VALUES (?, ?, 'drafted', '')",
                        (cur.lastrowid, today.isoformat()))
        self.db.commit()
        return self.latest(broker_id, kind)

    def set_gmail(self, request_id: int, thread_id: str, message_id: str) -> None:
        """Remember the Gmail thread of a request, to find the company's replies later."""
        self.db.execute("UPDATE requests SET gmail_thread_id = ?, gmail_message_id = ? WHERE id = ?",
                        (thread_id, message_id, request_id))
        self.db.commit()

    def gmail_ids(self, request_id: int) -> tuple[str | None, str | None]:
        row = self.db.execute("SELECT gmail_thread_id, gmail_message_id FROM requests WHERE id = ?",
                              (request_id,)).fetchone()
        return (row[0], row[1]) if row else (None, None)

    def seen_message(self, gmail_id: str) -> bool:
        return self.db.execute("SELECT 1 FROM messages WHERE gmail_id = ?", (gmail_id,)).fetchone() is not None

    def add_message(self, gmail_id: str, request_id: int, received: date, sender: str, subject: str,
                    category: str, saved_in: str, their_ref: str | None = None) -> None:
        self.db.execute("INSERT INTO messages (gmail_id, request_id, received, sender, subject, category, saved_in, "
                        "their_ref) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (gmail_id, request_id, received.isoformat(), sender, subject, category, saved_in, their_ref))
        self.db.commit()

    def request_of_message(self, gmail_id: str) -> str:
        """The kind (access, erasure...) of the request a saved message belongs to."""
        row = self.db.execute("SELECT r.kind FROM messages m JOIN requests r ON r.id = m.request_id "
                              "WHERE m.gmail_id = ?", (gmail_id,)).fetchone()
        return row[0] if row else "access"

    def set_letter(self, request_id: int, letter_path: str) -> None:
        """Point a request at a rewritten letter (only while it is still a draft)."""
        self.db.execute("UPDATE requests SET letter_path = ? WHERE id = ? AND status = 'drafted'",
                        (letter_path, request_id))
        self.db.commit()

    def mark(self, broker_id: str, status: str, on: date, kind: str = "access", note: str = "") -> Request:
        if status not in STATUSES:
            raise ValueError(f"status must be one of {', '.join(STATUSES)}")
        req = self.latest(broker_id, kind)
        if req is None:
            raise KeyError(f"no {kind} request for {broker_id}; draft one first")
        sent_on, due_on = req.sent_on, req.due_on
        if status == "sent":
            sent_on, due_on = on, add_months(on, 1)
        elif status == "extended":
            if sent_on is None:
                raise ValueError("cannot extend a request that was never sent")
            due_on = add_months(sent_on, 3)
        self.db.execute("UPDATE requests SET status = ?, sent_on = ?, due_on = ? WHERE id = ?",
                        (status, sent_on and sent_on.isoformat(), due_on and due_on.isoformat(), req.id))
        self.db.execute("INSERT INTO events (request_id, on_date, status, note) VALUES (?, ?, ?, ?)",
                        (req.id, on.isoformat(), status, note))
        self.db.commit()
        return self.latest(broker_id, kind)
