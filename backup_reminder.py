#!/usr/bin/env python3
"""Check when Pika last finished a backup, and if another is due.

  backup_reminder.py            show the date of your last backup
  backup_reminder.py --notify   send a reminder, but only if one is due

A backup is due every 3 months. While one is overdue, --notify reminds you at
most once a week. It only reads the dates in Pika's own record, never your
backups, and it sends nothing anywhere. The desktop widget uses this file too.
"""
import argparse
import calendar
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

# ---- Change these to be reminded more or less often ----
MONTHS = 3
REPEAT_DAYS = 7

RECORDS = (Path.home() / ".var/app/org.gnome.World.PikaBackup/config/pika-backup/history.json",
           Path.home() / ".config/pika-backup/history.json")
REMINDED = Path.home() / ".local/state/backup-reminder"


def finished(run):
    """When a backup finished, or None if it failed or was stopped."""
    outcome = run.get("outcome") if isinstance(run, dict) else None
    # Pika writes {"Completed": {details}}, or just a word when there are no details.
    if outcome != "Completed" and not (isinstance(outcome, dict) and "Completed" in outcome):
        return None
    try:
        # Pika writes billionths of a second, which Python doesn't need.
        return datetime.fromisoformat(re.sub(r"\.\d+", "", run["end"])).timestamp()
    except (KeyError, TypeError, ValueError):
        return None


def add_months(t, months):
    day = datetime.fromtimestamp(t)
    month = day.month - 1 + months
    year, month = day.year + month // 12, month % 12 + 1
    last = calendar.monthrange(year, month)[1]
    return day.replace(year=year, month=month, day=min(day.day, last)).timestamp()


def in_use(records=RECORDS):
    """Whether Pika has ever been opened here. If not, the widget doesn't mention backups."""
    return any(record.parent.is_dir() for record in records)


def check(records=RECORDS, now=None):
    """Return last (or None), due, overdue, and how many setups never finished one."""
    now = now or time.time()
    times, unfinished = [], 0
    for record in records:
        try:
            setups = json.loads(record.read_text())
        except (OSError, ValueError):
            continue
        for setup in setups.values() if isinstance(setups, dict) else ():
            if not isinstance(setup, dict):
                continue
            runs = [setup.get("last_completed"), *(setup.get("run") or [])]
            done = [t for t in map(finished, runs) if t and t < now + 86400]
            times += done
            unfinished += not done
    last = max(times, default=None)
    due = add_months(last, MONTHS) if last else now
    return {"last": last, "due": due, "overdue": now >= due, "unfinished": unfinished}


def date(t):
    day = datetime.fromtimestamp(t)
    return f"{day:%b} {day.day}" + (f", {day.year}" if day.year != datetime.now().year else "")


def words(state, now=None):
    """Return (headline, detail) for the widget and the notification."""
    if state["last"] is None:
        return "No finished backup yet", "Open Pika to start one"
    today = datetime.fromtimestamp(now or time.time()).date()
    days = (today - datetime.fromtimestamp(state["last"]).date()).days
    ago = "today" if days <= 0 else "yesterday" if days == 1 else f"{days} days ago"
    if state["overdue"]:
        return "Time to back up", f"Last backup was {ago}"
    return f"Backed up {ago}", f"Next reminder {date(state['due'])}"


def notify(title, body):
    """Send a desktop notification. Retry for a while, in case you've just logged in."""
    from gi.repository import Gio, GLib
    for attempt in range(8):
        try:
            Gio.bus_get_sync(Gio.BusType.SESSION).call_sync(
                "org.freedesktop.Notifications", "/org/freedesktop/Notifications",
                "org.freedesktop.Notifications", "Notify",
                GLib.Variant("(susssasa{sv}i)", (
                    "Backup reminder", 0, "org.gnome.World.PikaBackup", title, body, [],
                    {"urgency": GLib.Variant("y", 1)}, 0)),
                None, Gio.DBusCallFlags.NONE, 5000, None)
            return True
        except GLib.Error as err:
            problem = err.message
            if attempt < 7:
                time.sleep(15)
    print(f"The reminder couldn't be shown: {problem}", file=sys.stderr)
    return False


def remind(state):
    if not state["overdue"]:
        return 0
    try:
        if time.time() - REMINDED.stat().st_mtime < (REPEAT_DAYS - 0.5) * 86400:
            return 0
    except OSError:
        pass
    title, body = words(state)
    if not notify(title, f"{body}. Plug in your backup drive and open Pika."):
        return 1
    REMINDED.parent.mkdir(parents=True, exist_ok=True)
    REMINDED.touch()
    return 0


if __name__ == "__main__":
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--notify", action="store_true", help="send a reminder if one is due")
    args = parser.parse_args()
    found = check()
    if args.notify:
        sys.exit(remind(found))
    print(". ".join(words(found)) + ".")
    if found["last"] and found["unfinished"]:
        n = found["unfinished"]
        print(f"{n} of your backup setups in Pika {'has' if n == 1 else 'have'} "
              "never finished a backup.")
