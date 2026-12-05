#!/usr/bin/env python3
"""A minimal Life Dashboard Protocol receiver. Python 3.9 or newer, standard library only.

    export LIFE_DASHBOARD_SECRET=...   # or --secret, which other users on the machine can see in ps
    python3 receiver.py [--host 0.0.0.0] [--port 8765] [--db life-dashboard.db]

It verifies X-Signature over the raw body, answers 401 when it does not match, refuses a body that
is not JSON, that has a name twice in one object or that is of another major version with 400,
answers a test ping without storing anything, and keeps the rest in SQLite: records by type and
uuid, days (daily_totals, screen_time, activity_rings) by key and date, buckets by type and
window, and deletions. sequence settles what a late payload may change within one install, and
across installs the effective time does: the payload's timestamp, or the moment it arrived when
the timestamp lies after that (R41). One install per receiver: sequence counts per install. Every
body gets an answer, whatever is in it.
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import hmac
import json
import math
import os
import re
import socket
import sqlite3
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import NamedTuple

DAY_KEYS = ("daily_totals", "screen_time", "activity_rings")
DERIVED = ("sleep", "menstruation_period")  # the iOS app builds these, with a uuid from their first sample
HRV_METHOD = {"health_connect": "rmssd", "healthkit_ios": "sdnn"}  # what each app measures, when a record does not say
MAX_BODY = 32 * 1024 * 1024  # a backfill payload can be several megabytes
MAX_DEPTH = 64  # arrays and objects inside each other, the body's own object counted (R39)
SAFE = 2 ** 53 - 1  # the largest whole number a double holds exactly, and the largest sequence
MAX_CONNECTIONS = 64  # requests handled at once; one more is answered 503 right away
HEAD_SECONDS = 10  # the request line and the headers
BODY_SECONDS = 60  # the whole body
READ_SECONDS = 10  # one read: the apps give up after 10 seconds without progress too
KEY = re.compile(r"[a-z_][a-z0-9_]{0,63}")  # a payload key that goes into the log as it is
AHEAD = 10 * 60 * 1_000_000_000  # a timestamp this many nanoseconds after this receiver's clock is logged (R41)
ALTERNATING = 24 * 3600 * 1_000_000_000  # two new installs within this many nanoseconds: two installs on one address
SECOND = 1_000_000_000  # this receiver's clock reads less than this much earlier than before: the same moment, not a clock set back
CLOCK_HEADER = "X-Test-Clock"  # with --test-clock only: this receiver's clock for one request, for the vectors

# seq is the sequence of the payload a row came from, built its effective time (R41) and sender its
# source. seq is NULL when the payload had none or came from an earlier install.
# built is a whole number of nanoseconds, kept as text: SQLite's integers stop in the year 2262.
# highest is the highest sequence of the current install, seen this receiver's clock when the
# payload that carried it arrived, and began the effective time of the payload that showed the
# install was a new one. clock holds when the last payload arrived. All nanoseconds as text too.
SCHEMA = """
CREATE TABLE IF NOT EXISTS records (type TEXT, uuid TEXT, seq INTEGER, data TEXT, sender TEXT, built TEXT, PRIMARY KEY (type, uuid));
CREATE TABLE IF NOT EXISTS days (key TEXT, date TEXT, seq INTEGER, data TEXT, sender TEXT, built TEXT, PRIMARY KEY (key, date));
CREATE TABLE IF NOT EXISTS deleted (type TEXT, uuid TEXT, seq INTEGER, built TEXT, PRIMARY KEY (type, uuid));
CREATE TABLE IF NOT EXISTS buckets (type TEXT, start TEXT, data TEXT, sender TEXT, seq INTEGER, built TEXT, PRIMARY KEY (type, start));
CREATE TABLE IF NOT EXISTS applied (body TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS highest (seq INTEGER, built TEXT, began TEXT, seen TEXT);
CREATE TABLE IF NOT EXISTS clock (arrived TEXT);
"""
# What a database made by an earlier version of this file lacks. Each fails on a database that has it already.
ADDED = ("ALTER TABLE records ADD COLUMN sender TEXT", "ALTER TABLE days ADD COLUMN sender TEXT",
         "ALTER TABLE buckets ADD COLUMN sender TEXT", "ALTER TABLE records ADD COLUMN built TEXT",
         "ALTER TABLE days ADD COLUMN built TEXT", "ALTER TABLE deleted ADD COLUMN built TEXT",
         "ALTER TABLE highest ADD COLUMN built TEXT", "ALTER TABLE highest ADD COLUMN began TEXT",
         "ALTER TABLE buckets ADD COLUMN seq INTEGER", "ALTER TABLE buckets ADD COLUMN built TEXT",
         "ALTER TABLE highest ADD COLUMN seen TEXT")


class Origin(NamedTuple):
    """The payload a record, a day, a bucket or a deletion came from."""
    seq: int | None  # sequence: orders the payloads of one install
    at: int | None  # the effective time in nanoseconds: its timestamp, or the moment it arrived when that is earlier (R41)
    source: str | None  # the top-level source: which sender built it
    earlier: bool = False  # of an earlier install: it has no sequence any more, and its effective time orders it (R38)

    @property
    def built(self) -> str | None:
        """The effective time as the database keeps it."""
        return None if self.at is None else str(self.at)


def signature_ok(secret: str, body: bytes, header: str | None) -> bool:
    """X-Signature is sha256= and the lowercase hex HMAC-SHA256 of the raw body, keyed with the secret's UTF-8."""
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), (header or "").encode("utf-8"))


# All of a JSON text that is not a bracket: a string, with its escapes, and what lies between two brackets.
# The string is written so that every character has one way to match: no backtracking on a long one.
NOT_A_BRACKET = re.compile(r'''"[^"\\]*(?:\\.[^"\\]*)*"?|[^][{}"]+''', re.DOTALL)


def depth(text: str) -> int:
    """How many arrays and objects lie inside each other in a JSON text, counted on the text before
    anything is built from it: it is the parser that runs out of stack on ten thousand levels. A
    bracket inside a string does not count. Counting stops past MAX_DEPTH."""
    level = deepest = 0
    for bracket in NOT_A_BRACKET.sub("", text):
        level += 1 if bracket in "[{" else -1
        if level > max(deepest, MAX_DEPTH):
            return level
        deepest = max(deepest, level)
    return deepest


def parse(body: bytes) -> object:
    """The body as JSON (RFC 8259), or None when it is not, so that every receiver reads the same bytes
    the same way (R29, R39, R42). UTF-8 only. A BOM in front is skipped: a sender must not write one,
    and reading past it loses nothing. Python's parser takes more than JSON has unless told otherwise:
    NaN and Infinity, a number too large for a double (1e400), and half a surrogate pair in a string
    ("\\ud800"), which is not text that can be stored. It also keeps the last of two members with one
    name where another parser keeps the first, so a name twice in one object is refused, at every
    depth. Nesting stops at MAX_DEPTH."""
    def not_json(text: str) -> None:
        raise ValueError(text)

    def unique(members: list) -> dict:
        # The names as they read after their escapes: "a" and "\\u0061" are one name.
        value = dict(members)
        return value if len(value) == len(members) else not_json("a name twice in one object")

    def finite(text: str) -> float:
        value = float(text)
        return value if math.isfinite(value) else not_json(text)

    def whole(text: str) -> int | float:
        # Past 2^53 a whole number is the double nearest it, as it is to every parser that reads doubles.
        value = int(text)
        return value if abs(value) <= SAFE else finite(text)

    try:
        text = body.decode("utf-8").removeprefix("\ufeff")
        if depth(text) > MAX_DEPTH:
            return None
        payload = json.loads(text, parse_constant=not_json, parse_float=finite, parse_int=whole, object_pairs_hook=unique)
        json.dumps(payload, ensure_ascii=False).encode("utf-8")  # fails on half a surrogate pair, in a name or a value
    except ValueError:
        return None
    return payload


def number(value: object) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def sequence(value: object) -> int | None:
    """sequence is a whole number from 0 to 2^53 - 1. Anything else is read as no sequence (R31)."""
    return int(value) if number(value) and 0 <= value <= SAFE and float(value).is_integer() else None


def combine(old: dict, new: dict) -> dict:
    """Two parts of one bucket window as one: counts and totals added, the range widened, the average weighted."""
    counts = [b["sample_count"] if number(b.get("sample_count")) else 0 for b in (old, new)]
    out = {**old, **new, "sample_count": sum(counts)}
    out.pop("complete", None)  # the stored window was whole; with a part added nobody vouches for the sum
    for key, join in (("total", sum), ("min", min), ("max", max)):
        if number(old.get(key)) and number(new.get(key)):
            out[key] = join((old[key], new[key]))
    if number(old.get("avg")) and number(new.get("avg")) and sum(counts):
        out["avg"] = (old["avg"] * counts[0] + new["avg"] * counts[1]) / sum(counts)
    for key in ("sample_count", "total", "avg"):  # a sum of two huge figures can pass what a double holds
        if key in out and not math.isfinite(out[key]):
            del out[key]  # a figure without a finite value is left out
    sources = [s for b in (old, new) if isinstance(b.get("sources"), list) for s in b["sources"] if isinstance(s, str)]
    if sources:
        out["sources"] = list(dict.fromkeys(sources))
    return out


def newer(seq: int | None, built: str | None, origin: Origin) -> bool:
    """Whether what a payload carries may replace what is stored with seq and built. Against a payload
    of an earlier install the effective time decides (R38, R41): the stored one stays when it came
    from a payload with a later one, and at the same instant when the current install stored it,
    which a seq shows. Otherwise sequence decides, whatever the phone's clock said, and without one
    on either side nothing is known to be older (R31)."""
    if origin.earlier:
        return built is None or origin.at > int(built) or (origin.at == int(built) and seq is None)
    return seq is None or origin.seq is None or origin.seq >= seq


def deleted_later(seq: int | None, built: str | None, origin: Origin) -> bool:
    """Whether a tombstone with seq and built is newer than a payload. Within one install sequence
    decides and the clock says nothing: a record written again by a later payload comes back, also
    when the phone's clock was set back in between. Across installs, or without a sequence on
    either side, the effective time decides (R25, R41); at the same instant the record is stored
    again, unless the current install deleted it and the payload is of an earlier one."""
    if seq is not None and origin.seq is not None:
        return seq > origin.seq
    if built is None or origin.at is None:
        return False
    return int(built) > origin.at or (int(built) == origin.at and seq is not None and origin.earlier)


# The one form of a time in the protocol: RFC 3339 with an upper case T, Z or an offset, and a
# fraction of 0 to 9 digits. The TypeScript receiver has the same pattern and the same arithmetic.
TIME = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]{1,9}))?"
                  r"(?:Z|([+-])([0-9]{2}):([0-9]{2}))")
MONTH_DAYS = (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31)


def instant(text: object) -> int | None:
    """Nanoseconds since the epoch for a time in that form, a whole number, so that two times compare
    to the last digit (R40). None for anything else: a time this receiver cannot read is one it does
    not have. No lower case t or z, no space for the T, no missing zone or offset without a colon, no
    hour 24, no second 60 and no year 0000."""
    match = TIME.fullmatch(text) if isinstance(text, str) else None
    if not match:
        return None
    year, month, day, hour, minute, second, offset_hours, offset_minutes = (
        int(match[group] or 0) for group in (1, 2, 3, 4, 5, 6, 9, 10))
    leap = year % 4 == 0 and (year % 100 != 0 or year % 400 == 0)
    if not (year >= 1 and 1 <= month <= 12 and 1 <= day <= MONTH_DAYS[month - 1] + (leap and month == 2)
            and hour <= 23 and minute <= 59 and second <= 59 and offset_hours <= 23 and offset_minutes <= 59):
        return None
    # The days from 1970-01-01 to this date. A year counted from March has its leap day last, and
    # every five months from March hold 153 days.
    years = year - (month < 3)
    days = years * 365 + years // 4 - years // 100 + years // 400 + (153 * ((month + 9) % 12) + 2) // 5 + day - 719469
    offset = (offset_hours * 3600 + offset_minutes * 60) * (-1 if match[8] == "-" else 1)
    seconds = days * 86400 + hour * 3600 + minute * 60 + second - offset
    return seconds * 1_000_000_000 + int((match[7] or "").ljust(9, "0"))


def span(kind: str, record: dict) -> tuple[float, float] | None:
    """The time a record the iOS app builds itself covers, in seconds: a night of sleep, or a period."""
    if kind == "sleep":
        end, length = instant(record.get("session_end_time")), record.get("duration_seconds")
        return (end / 1e9 - length, end / 1e9) if end is not None and number(length) else None
    start, end = instant(record.get("start_time")), instant(record.get("end_time"))
    return (start / 1e9, end / 1e9) if start is not None and end is not None else None


class Store:
    def __init__(self, path: str) -> None:
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.executescript(SCHEMA)
        for change in ADDED:
            with contextlib.suppress(sqlite3.OperationalError):  # the column is there already
                self.db.execute(change)
        # Version 1.2 kept the timestamp of a deletion and of the highest sequence as seconds, in a column
        # at. A double of seconds is exact to the microsecond, and the apps write no more than that.
        for table in ("deleted", "highest"):
            with contextlib.suppress(sqlite3.OperationalError), self.db:  # a database of this version has no at
                for row, at in self.db.execute(f"SELECT rowid, at FROM {table} WHERE built IS NULL AND at IS NOT NULL").fetchall():
                    self.db.execute(f"UPDATE {table} SET built = ? WHERE rowid = ?", (str(round(at * 1_000_000) * 1000), row))
        # Up to version 1.3 the highest sequence went with the timestamp of its payload, not with the
        # moment it arrived. The timestamp is the closest there is to that moment.
        with self.db:
            self.db.execute("UPDATE highest SET seen = built WHERE seen IS NULL")
        self.lock = threading.Lock()

    def apply(self, payload: dict, body: bytes, now: int | None = None) -> list[str]:
        """Stores what a payload carries; body is the bytes it arrived as, and now this receiver's clock
        when it arrived, in nanoseconds. A heartbeat needs no case of its own: it carries a writeback
        block and nothing to store. A payload that has deletions or records next to that block is not
        one, and is applied like any other. Returns what there is to tell whoever runs this receiver."""
        source, built, notes = payload.get("source"), instant(payload.get("timestamp")), []
        stored: set[tuple[str, str]] = set()  # what this payload stored, so its own records never replace each other
        buckets: list[tuple[str, dict]] = []
        with self.lock, self.db:
            now = self._arrival(time.time_ns() if now is None else now)
            if built is not None and built - now > AHEAD:
                notes.append(f"timestamp {payload['timestamp']} is more than 10 minutes ahead of this receiver's clock: "
                             "the payload is ordered by the moment it arrived (R41). Check the clock of the phone, and of this receiver")
            # The effective time (R41). A timestamp in the future would otherwise outrank everything
            # that arrives until that day comes: no later total, edit or deletion would apply.
            origin = Origin(sequence(payload.get("sequence")), None if built is None else min(built, now),
                            source if isinstance(source, str) else None)
            origin = self._install(origin, now, notes)
            # Deletions first, so a record in the same payload that replaces a deleted one stays.
            deletions = payload.get("deleted_records")
            for item in deletions if isinstance(deletions, list) else []:
                if isinstance(item, dict) and isinstance(item.get("type"), str) and isinstance(item.get("uuid"), str):
                    self._delete(item["type"], item["uuid"], origin)
            for key, value in payload.items():
                if key == "deleted_records" or not isinstance(value, list):
                    continue
                for item in value:
                    if not isinstance(item, dict):
                        continue
                    if key in DAY_KEYS and isinstance(item.get("date"), str):
                        # screen_time is the one source of a Screen Time payload; any other source,
                        # known or not, is a health payload, which has no such days.
                        if key != "screen_time" or source == "screen_time":
                            self._day(key, item, origin)
                    elif isinstance(item.get("bucket_start"), str):
                        buckets.append((key, item))
                    elif isinstance(item.get("uuid"), str):
                        self._record(key, item, origin, stored)
            # Records and days can be applied twice; a bucket that is combined twice counts twice.
            # So remember the bodies whose buckets went in, and leave those of a repeat out.
            if buckets and self.db.execute("INSERT OR IGNORE INTO applied VALUES (?)",
                                           (hashlib.sha256(body).hexdigest(),)).rowcount:
                for key, item in buckets:
                    self._bucket(key, item, origin)
        return notes

    def _arrival(self, clock: int) -> int:
        """When a payload arrived: this receiver's clock, and of two payloads the later one arrived
        later (R41). A clock that gives the same reading twice, or one a little earlier, is taken a
        step past the previous arrival: a payload that arrives after the one that began an install
        is then later than that start, however coarse the clock. A reading a second or more earlier
        is a clock that was set back: it is believed, since holding on to a moment that is still to
        come would order every payload by it until that moment came."""
        last = self.db.execute("SELECT arrived FROM clock").fetchone()
        if last is not None and 0 <= int(last[0]) - clock < SECOND:
            clock = int(last[0]) + 1
        self.db.execute("DELETE FROM clock")
        self.db.execute("INSERT INTO clock (arrived) VALUES (?)", (str(clock),))
        return clock

    def _install(self, origin: Origin, now: int, notes: list[str]) -> Origin:
        """Which install a payload is of, and with that whether its sequence still says anything.
        sequence starts again at 1 after a reinstall. A payload with a lower sequence than the highest
        applied, and an effective time after the moment that highest one arrived, comes from a new
        install (R19): forget the stored sequence numbers, and remember its effective time as the
        start of the install. A late payload of this install was built before the highest one, so
        before that one arrived, whatever the phone's clock said when either was built: it never
        looks new, also not after the clock was set back. A payload with a sequence whose effective
        time is not after that start is of an earlier install (R38): its sequence compares with
        nothing and does not count as the highest, and its effective time decides what it may replace."""
        seq, at = origin.seq, origin.at
        if seq is None or at is None:
            return origin
        highest, seen, began = self.db.execute("SELECT seq, seen, began FROM highest").fetchone() or (None, None, None)
        seen, began = None if seen is None else int(seen), None if began is None else int(began)
        if (seen is not None and seen > now) or (began is not None and began > now):
            # This receiver's own clock was set back. Nothing arrived, and no install began, later
            # than now: a moment that is still to come would keep every new install from being
            # recognised, and every payload of this one from counting as its own, until it came.
            seen, began = None if seen is None else min(seen, now), None if began is None else min(began, now)
            self.db.execute("UPDATE highest SET seen = ?, began = ?", (None if seen is None else str(seen),
                                                                       None if began is None else str(began)))
        if began is not None and at <= began:
            return origin._replace(seq=None, earlier=True)
        if highest is not None and seq < highest:
            if seen is None or at <= seen:
                return origin  # a late payload of this install
            for table in ("records", "days", "deleted", "buckets"):
                self.db.execute(f"UPDATE {table} SET seq = NULL")
            if began is not None and at - began < ALTERNATING:
                notes.append("sequence started again twice within a day: two installs seem to send to this address, and "
                             "each new payload of one replaces the days of the other. Give each install an address of its own (R32, R43)")
            began = at
        self.db.execute("DELETE FROM highest")
        self.db.execute("INSERT INTO highest (seq, seen, began) VALUES (?, ?, ?)", (seq, str(now), None if began is None else str(began)))
        return origin

    def _deleted_later(self, kind: str, uuid: object, origin: Origin) -> bool:
        """Deleted by a newer payload than this one: it stays deleted. Newer by sequence within one
        install, by effective time otherwise: the sequence of another install says nothing here, and a
        replayed payload of an old install must not bring a record back."""
        if not isinstance(uuid, str):
            return False
        ids = (uuid, uuid.split("#", 1)[0])  # a sample <record id>#<ms> goes with its record
        gone = self.db.execute("SELECT seq, built FROM deleted WHERE type = ? AND uuid IN (?, ?)", (kind, *ids)).fetchall()
        return any(deleted_later(seq, built, origin) for seq, built in gone)

    def _delete(self, kind: str, uuid: str, origin: Origin) -> None:
        seq = origin.seq
        if not self._deleted_later(kind, uuid, origin):  # an older deletion does not weaken a newer one
            # The tombstone keeps the effective time next to the sequence: it is what still orders it after a reinstall.
            self.db.execute("INSERT OR REPLACE INTO deleted (type, uuid, seq, built) VALUES (?, ?, ?, ?)",
                            (kind, uuid, seq, origin.built))
        # A heart rate deletion names the record; its samples are stored as <uuid>#<ms>.
        rows = self.db.execute("SELECT uuid, seq, built, data FROM records WHERE type = ? AND (uuid = ? OR substr(uuid, 1, ?) = ?)",
                               (kind, uuid, len(uuid) + 1, uuid + "#")).fetchall()
        if kind == "sleep":  # on iOS a sleep deletion names a stage, and the night is not sent again for it
            rows += self.db.execute("SELECT uuid, seq, built, data FROM records WHERE type = 'sleep' AND uuid != ?",
                                    (uuid,)).fetchall()
        for row_uuid, row_seq, row_built, data in rows:
            if not newer(row_seq, row_built, origin):  # a copy from a newer payload than this deletion stays
                continue
            if row_uuid == uuid or row_uuid.startswith(uuid + "#"):
                self.db.execute("DELETE FROM records WHERE type = ? AND uuid = ?", (kind, row_uuid))
                continue
            session = json.loads(data)
            stages = session.get("stages") if isinstance(session.get("stages"), list) else []
            kept = [s for s in stages if not (isinstance(s, dict) and s.get("uuid") == uuid)]
            if not kept and stages:
                self.db.execute("DELETE FROM records WHERE type = 'sleep' AND uuid = ?", (row_uuid,))
            elif len(kept) < len(stages):
                self.db.execute("UPDATE records SET data = ? WHERE type = 'sleep' AND uuid = ?",
                                (json.dumps({**session, "stages": kept}), row_uuid))

    def _day(self, key: str, day: dict, origin: Origin) -> None:
        stored = self.db.execute("SELECT seq, built, data FROM days WHERE key = ? AND date = ?", (key, day["date"])).fetchone()
        if stored is not None and not newer(stored[0], stored[1], origin):
            return
        held = json.loads(stored[2]) if stored is not None else {}
        if key == "daily_totals":
            # A field left out is unknown, not 0 (iOS leaves one out when its query failed): keep the stored one.
            day = {**held, **day}
        elif key == "screen_time" and "slots" not in day:
            # A day without slots is one this payload does not cover: keep the stored quarters.
            day = {**day, **{k: held[k] for k in ("slot_minutes", "slots") if k in held}}
        self.db.execute("INSERT OR REPLACE INTO days (key, date, seq, data, sender, built) VALUES (?, ?, ?, ?, ?, ?)",
                        (key, day["date"], origin.seq, json.dumps(day), origin.source, origin.built))

    def _bucket(self, kind: str, bucket: dict, origin: Origin) -> None:
        """A window that comes again replaces the stored one when it says complete, and adds to it
        otherwise (R33). A whole window is a version like a record or a day: it does not replace one
        that came from a newer payload (R17, R38). A part is added, also from a late payload of this
        install, which no other payload repeats; not from a payload of an earlier install when the
        window came from a payload with a later effective time, which was built later and covers it.
        The window keeps the sequence and the effective time of the newest payload that went into it."""
        key = (kind, bucket["bucket_start"])
        stored = self.db.execute("SELECT seq, built, data FROM buckets WHERE type = ? AND start = ?", key).fetchone()
        whole = bucket.get("complete") is True
        seq, built = origin.seq, origin.built
        if stored is not None:
            late = not newer(stored[0], stored[1], origin)
            if late and (whole or origin.earlier):
                return
            if not whole:
                bucket = combine(json.loads(stored[2]), bucket)
                if late:
                    seq, built = stored[0], stored[1]
        self.db.execute("INSERT OR REPLACE INTO buckets (type, start, data, sender, seq, built) VALUES (?, ?, ?, ?, ?, ?)",
                        (*key, json.dumps(bucket), origin.source, seq, built))

    def _record(self, kind: str, record: dict, origin: Origin, fresh: set) -> None:
        uuid, seq = record["uuid"], origin.seq
        if self._deleted_later(kind, uuid, origin):
            return
        stored = self.db.execute("SELECT seq, built, data FROM records WHERE type = ? AND uuid = ?", (kind, uuid)).fetchone()
        if stored is not None and not newer(stored[0], stored[1], origin):
            return
        if kind == "exercise" and stored is not None:
            # Left out is unknown, not gone: Android sends a session without them when it ran out of time.
            held = json.loads(stored[2])
            record = {**record, **{k: held[k] for k in ("kcal", "meters") if k in held and k not in record}}
        if kind == "sleep" and isinstance(record.get("stages"), list):
            stages = [s for s in record["stages"]
                      if not (isinstance(s, dict) and self._deleted_later("sleep", s.get("uuid"), origin))]
            if len(stages) < len(record["stages"]):
                record = {**record, "stages": stages}
        if kind in DERIVED and origin.source == "healthkit_ios":
            # iOS derives a night's or a period's uuid from its first sample, so the same one can come back
            # under a new uuid. A stored one from the same source that overlaps it is an older copy. Not one
            # from this payload: the app can split a night into two sessions that overlap.
            older = self._older_copies(kind, record, origin, fresh)
            if older is None:
                return
            for other in older:
                self.db.execute("DELETE FROM records WHERE type = ? AND uuid = ?", (kind, other))
        self.db.execute("INSERT OR REPLACE INTO records (type, uuid, seq, data, sender, built) VALUES (?, ?, ?, ?, ?, ?)",
                        (kind, uuid, seq, json.dumps(record), origin.source, origin.built))
        fresh.add((kind, uuid))

    def _older_copies(self, kind: str, record: dict, origin: Origin, fresh: set) -> list[str] | None:
        """The uuids of stored records this one replaces, or None when a newer one already covers its time."""
        mine, found = span(kind, record), []
        for uuid, seq, built, data in self.db.execute("SELECT uuid, seq, built, data FROM records WHERE type = ? AND uuid != ?",
                                                      (kind, record["uuid"])).fetchall():
            other = json.loads(data)
            theirs = span(kind, other)
            if (kind, uuid) not in fresh and mine and theirs and other.get("source") == record.get("source") \
                    and mine[0] <= theirs[1] and theirs[0] <= mine[1]:
                if not newer(seq, built, origin):
                    return None
                found.append(uuid)
        return found

    def state(self) -> dict:
        """What is stored, in the shape of a case's state in vectors/payloads.json."""
        out: dict = {"records": {}, "days": {}, "buckets": {}}
        with self.lock:
            for part, columns in (("records", "type, uuid"), ("days", "key, date"), ("buckets", "type, start")):
                for kind, key, data in self.db.execute(f"SELECT {columns}, data FROM {part}"):
                    out[part].setdefault(kind, {})[key] = json.loads(data)
        return out

    def hrv(self) -> dict[str, list[dict]]:
        """Heart rate variability as one series per method, never mixed: Android's figure is RMSSD and the
        iPhone's SDNN. A record or a bucket says which in method; one that does not is read by the source
        of its payload, and under unknown when that is another sender's."""
        out: dict[str, list[dict]] = {}
        with self.lock:
            for table in ("records", "buckets"):
                for data, sender in self.db.execute(f"SELECT data, sender FROM {table} WHERE type = 'heart_rate_variability'"):
                    value = json.loads(data)
                    method = value.get("method")
                    out.setdefault(method if isinstance(method, str) else HRV_METHOD.get(sender, "unknown"), []).append(value)
        return out


class Reader:
    """The request as http.server reads it, with a limit on every read and a deadline for the head and
    then for the body. A socket timeout alone limits one read, so a client that sends a byte every few
    seconds would keep its thread for good."""

    def __init__(self, connection: socket.socket) -> None:
        self.connection, self.buffer = connection, b""
        self.deadline = time.monotonic() + HEAD_SECONDS

    def _receive(self, size: int = 65536) -> bytes:
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise TimeoutError("the request took too long")
        self.connection.settimeout(min(READ_SECONDS, left))
        return self.connection.recv(size)

    def readline(self, limit: int) -> bytes:
        while b"\n" not in self.buffer and len(self.buffer) < limit:
            chunk = self._receive()
            if not chunk:
                break
            self.buffer += chunk
        end = min(self.buffer.find(b"\n") + 1 or len(self.buffer), limit)
        line, self.buffer = self.buffer[:end], self.buffer[end:]
        return line

    def body(self, length: int) -> bytes | None:
        """The body in chunks, as it arrives, so memory follows what was sent rather than what was declared.
        None when the client hangs up before the end."""
        self.deadline = time.monotonic() + BODY_SECONDS
        chunks, self.buffer = [self.buffer[:length]], self.buffer[length:]
        left = length - len(chunks[0])
        while left:
            chunk = self._receive(min(left, 65536))
            if not chunk:
                return None
            chunks.append(chunk)
            left -= len(chunk)
        return b"".join(chunks)

    def close(self) -> None:
        pass


class Handler(BaseHTTPRequestHandler):
    server: Receiver
    rfile: Reader

    def setup(self) -> None:
        super().setup()
        self.rfile.close()
        self.rfile = Reader(self.connection)

    def do_POST(self) -> None:
        try:
            length = int(self.headers["Content-Length"])
        except (TypeError, ValueError):
            return self._reply(411, {"error": "Content-Length required"})  # the apps always send it
        if length < 0:
            return self._reply(400, {"error": "bad Content-Length"})
        if length > MAX_BODY:
            return self._reply(413, {"error": "payload too large"})
        body = self.rfile.body(length)
        if body is None:
            return self._reply(400, {"error": "incomplete body"})
        # Over the bytes as they arrived, before parsing: parsed and written again they differ.
        if not signature_ok(self.server.secret, body, self.headers.get("X-Signature")):
            return self._reply(401, {"error": "invalid signature"})
        payload = parse(body)
        if not isinstance(payload, dict):
            return self._reply(400, {"error": "not a JSON object as the protocol reads one"})
        protocol = payload.get("protocol")  # absent or null means 1.x; another major is not ours to read
        if protocol is not None and not (isinstance(protocol, str) and protocol.split(".")[0] == "1"):
            return self._reply(400, {"error": "unsupported protocol version"})
        notes: list[str] = []
        if payload.get("test") is not True:  # a test ping carries no data
            # This receiver's clock, or with --test-clock the one a vector gives for this request.
            now = instant(self.headers.get(CLOCK_HEADER)) if self.server.test_clock else None
            try:
                notes = self.server.store.apply(payload, body, now)
            except Exception:  # a fault here is ours, not the sender's: the app tries a 500 again, a closed socket says nothing
                self.server.handle_error(self.request, self.client_address)
                return self._reply(500, {"error": "the receiver failed on this payload"})
        self._reply(200, {}, payload)
        if self.server.log:
            for note in notes:
                print(f"note: {note}", flush=True)

    def do_GET(self) -> None:
        self._reply(200, {"receiver": "life-dashboard-protocol python reference"})

    def do_other(self) -> None:
        self._reply(405, {"error": "use POST"})

    do_PUT = do_PATCH = do_DELETE = do_other

    def _reply(self, status: int, answer: dict, payload: dict | None = None) -> None:
        # No X-Signature on the answer: a wrong one would fail the app's check after pairing.
        data = json.dumps(answer).encode()
        self.connection.settimeout(READ_SECONDS)
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)
        if self.server.log and self.command == "POST":
            # Counts only: the values are health data, and the request line can hold a token.
            source = (payload or {}).get("source")  # which sender, known or not
            counts = " ".join(f"{k}={len(v)}" for k, v in (payload or {}).items() if isinstance(v, list) and KEY.fullmatch(k))
            label = source if isinstance(source, str) and re.fullmatch(r"[a-z][a-z0-9_.-]{1,63}", source) else "-"
            print(f"{status} {self.headers.get('Content-Length', '-')} bytes {label} {counts}".rstrip(), flush=True)

    def log_message(self, fmt: str, *args) -> None:
        pass  # keep request lines, and with them any token in a URL, out of the log


class Receiver(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = MAX_CONNECTIONS

    def __init__(self, address: tuple[str, int], secret: str, store: Store, log: bool = False, test_clock: bool = False) -> None:
        super().__init__(address, Handler)
        self.secret, self.store, self.log, self.test_clock = secret, store, log, test_clock
        self.slots = threading.BoundedSemaphore(MAX_CONNECTIONS)

    def process_request(self, request, client_address) -> None:
        if self.slots.acquire(blocking=False):  # at most MAX_CONNECTIONS threads
            return super().process_request(request, client_address)
        # Full. Waiting here for a thread would let a few slow clients keep everyone out, so say so
        # at once and go on accepting. The app tries a 503 again.
        with contextlib.suppress(OSError):
            request.settimeout(1)
            request.sendall(b"HTTP/1.1 503 Service Unavailable\r\nConnection: close\r\nContent-Length: 0\r\n\r\n")
        self.shutdown_request(request)

    def process_request_thread(self, request, client_address) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address) -> None:
        if not isinstance(sys.exc_info()[1], OSError):  # a client that hangs up or stalls is not news
            super().handle_error(request, client_address)


def main() -> None:
    parser = argparse.ArgumentParser(description="Minimal Life Dashboard Protocol receiver")
    parser.add_argument("--secret", default=os.environ.get("LIFE_DASHBOARD_SECRET", ""),
                        help="the signing secret; defaults to $LIFE_DASHBOARD_SECRET")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--db", default="life-dashboard.db")
    parser.add_argument("--state", action="store_true",
                        help="print what the database holds as JSON, in the shape of a vector's state, and exit")
    parser.add_argument("--test-clock", action="store_true",
                        help=f"for vectors/check_receiver.py --clock-header {CLOCK_HEADER}: take this receiver's clock from "
                        "that header of a request. The header is not signed: never on a receiver a phone sends to")
    args = parser.parse_args()
    if args.state:  # for vectors/check_receiver.py --state-command
        store = Store(args.db)
        methods = {value.get("uuid", value.get("bucket_start")): method for method, series in store.hrv().items() for value in series}
        print(json.dumps({**store.state(), "hrv": methods}))
        return
    secret = args.secret.strip()
    if len(secret) < 16:
        parser.error("the secret must be at least 16 characters; make one with "
                     "python3 -c 'import secrets; print(secrets.token_urlsafe(32))'")
    os.umask(0o077)  # the database holds health data: readable by its owner only
    server = Receiver((args.host, args.port), secret, Store(args.db), log=True, test_clock=args.test_clock)
    print(f"Listening on http://{args.host}:{server.server_port}/, storing in {args.db}", flush=True)
    if args.test_clock:
        print(f"Test clock: the clock is taken from the {CLOCK_HEADER} header of a request. Not for a receiver a phone sends to.", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        sys.exit(0)


if __name__ == "__main__":
    main()
