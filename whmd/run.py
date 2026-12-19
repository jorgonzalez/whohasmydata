"""Daily check, meant to run once a day from launchd without Claude.

It collects new replies (the same scoped search as `whmd inbox`), then looks at the
deadlines, and tells the user in one macOS notification what needs attention:
new replies, requests past their deadline, deadlines in the next few days, or a
Gmail connection that has to be renewed. It never sends anything.
"""
from __future__ import annotations

import subprocess
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from pathlib import Path
from xml.sax.saxutils import escape

from . import tracker

SOON_DAYS = 3
LABEL = "io.github.whohasmydata.daily"
TITLE = "whohasmydata"


@dataclass
class Report:
    new: list[str] = field(default_factory=list)       # "broker: what it looks like"
    overdue: list[str] = field(default_factory=list)   # "broker (due YYYY-MM-DD)"
    soon: list[str] = field(default_factory=list)
    problem: str | None = None

    def lines(self) -> list[str]:
        out = [f"New reply: {n}" for n in self.new]
        out += [f"Overdue: {o}" for o in self.overdue]
        out += [f"Due soon: {s}" for s in self.soon]
        if self.problem:
            out.append(f"Could not check Gmail: {self.problem}")
        return out or ["Nothing new; no deadline in the next few days."]

    def notification(self) -> str | None:
        """One short line for the notification, or None when there is nothing to say."""
        parts = []
        if self.new:
            parts.append(f"{len(self.new)} new repl{'y' if len(self.new) == 1 else 'ies'} "
                         f"({', '.join(sorted({n.split(':')[0] for n in self.new}))})")
        if self.overdue:
            parts.append(f"overdue: {', '.join(o.split(' ')[0] for o in self.overdue)}")
        if self.soon:
            parts.append(f"due soon: {', '.join(s.split(' ')[0] for s in self.soon)}")
        if self.problem:
            parts.append("Gmail needs `python3 -m whmd gmail connect`" if "expired" in self.problem
                         or "not connected" in self.problem else "Gmail check failed, see private/run.log")
        return "; ".join(parts) or None


def check(t: tracker.Tracker, today: date, collect) -> Report:
    """`collect()` returns the new replies (inbox.collect with its arguments bound)."""
    from .gmail import GmailError
    report = Report()
    try:
        for r in collect():
            if r.marked:
                what = f"marked {r.marked}"
            elif getattr(r, "disputed", False):
                what = f"rules say {r.category}, model says {r.llm_category}, read it"
            else:
                what = f"{r.category}, read it"
            report.new.append(f"{r.broker_id}: {what}")
    except (GmailError, OSError) as e:  # OSError covers no network
        report.problem = str(e)
    for r in t.all():
        if r.status not in tracker.WAITING or r.due_on is None:
            continue
        left = (r.due_on - today).days
        if left < 0:
            report.overdue.append(f"{r.broker_id} {r.kind} (due {r.due_on})")
        elif left <= SOON_DAYS:
            report.soon.append(f"{r.broker_id} {r.kind} (due {r.due_on})")
    return report


def notify(text: str, runner=subprocess.run, platform: str = sys.platform) -> bool:
    """Show a macOS notification. The text goes in as an argument, never into the script."""
    if platform != "darwin":
        return False
    runner(["osascript", "-e", "on run argv", "-e",
            "display notification (item 1 of argv) with title (item 2 of argv)", "-e", "end run",
            text, TITLE], check=False, capture_output=True, timeout=30)
    return True


def stamp(now=datetime.now) -> str:
    return now().strftime("%Y-%m-%d %H:%M")


def plist(root: Path, python: str, hour: int, minute: int) -> str:
    """launchd job: `whmd run --notify` every day at hour:minute, output appended to private/run.log.
    A Mac that is asleep at that time runs it when it wakes up."""
    log = escape(str(root / "private" / "run.log"))
    args = "".join(f"\n        <string>{escape(a)}</string>" for a in (python, "-m", "whmd", "run", "--notify"))
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>Label</key>
    <string>{LABEL}</string>
    <key>ProgramArguments</key>
    <array>{args}
    </array>
    <key>WorkingDirectory</key>
    <string>{escape(str(root))}</string>
    <key>StartCalendarInterval</key>
    <dict>
        <key>Hour</key>
        <integer>{hour}</integer>
        <key>Minute</key>
        <integer>{minute}</integer>
    </dict>
    <key>StandardOutPath</key>
    <string>{log}</string>
    <key>StandardErrorPath</key>
    <string>{log}</string>
</dict>
</plist>
"""
