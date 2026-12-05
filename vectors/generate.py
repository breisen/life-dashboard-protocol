#!/usr/bin/env python3
"""Builds vectors/payloads.json, vectors/senders.json and vectors/malformed.json.

payloads.json is for receivers: request bodies, their X-Signature, the status a receiver answers and
what it ends up with. senders.json is for senders: requests a sender could make, good and bad, with
the verdict vectors/check_sender.py gives them. malformed.json is a few hundred correctly signed
bodies that no sender writes, with the status a receiver answers: every one gets an answer.

Standard library only, and deterministic: the same script always writes the same bytes.

    python3 vectors/generate.py           # write the files
    python3 vectors/generate.py --check   # exit 1 when a file differs from what this builds

The bodies are not captured from a phone. They are built here from the apps' documentation and
code, and written the way each app's JSON writer writes them: the Android app writes keys in the
order it builds them, without spaces, doubles always with a decimal point and text as raw UTF-8;
the iOS app writes keys sorted, without spaces, every / escaped as \\/, whole doubles without a
decimal point and text as raw UTF-8. The expected state of each case is written out by hand below
from the records that went in, not computed by a receiver.

Every case has a level: "must" when a receiver that meets the MUSTs of the specification passes
it, "should" when it also needs a SHOULD, "may" when it checks a choice the specification leaves
open. vectors/README.md says which rule each case rests on. A case that needs a specification
later than 1.0 names it in "since".

Every request has a clock: the receiver's clock at the moment the request arrives, which decides
together with the timestamp how payloads of different installs are ordered (R41). It is a second
or two after the payload was built, or one second after the request before it when the payload
arrives late; a case gives it by hand where the phone's clock is wrong. A case whose state is only
reached on those clocks says "needs_clock".
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import math
import sys
import uuid as uuidlib
from datetime import datetime, timezone
from pathlib import Path

OUT = Path(__file__).with_name("payloads.json")
SENDERS_OUT = Path(__file__).with_name("senders.json")
MALFORMED_OUT = Path(__file__).with_name("malformed.json")
MALFORMED_VERSION = 2
VECTORS_VERSION = 5
SENDER_VECTORS_VERSION = 3
SPEC_VERSION = "1.3.0"

# A secret as a receiver should make one: 32 random bytes, base64url (secrets.token_urlsafe(32)).
SECRET = "q7Vx2LmN9pRt4KwZ8sYb3HcJ6fGd1EaU0oTiXnQyWvM"
# The secret of some other receiver, for the request this receiver must refuse.
OTHER_SECRET = "Zr4Tn8Kq1Wx6Lp3Hv9Bm2Yc7Jd5Fs0Ga8Ue3RwXk"
# A secret that looks like hex. The key is still its text, never the decoded bytes.
HEX_SECRET = "5f1d3c9a7be0426884d2a6c1f09b73e5d8a4c2b6e1f70935a8c6d4b2e0f19375"
# A secret typed by hand with letters outside ASCII. The key is its UTF-8, never Latin-1.
NON_ASCII_SECRET = "geheim-wachtwoord-é-ü-€"

ANDROID_VERSION = "1.36.0"
IOS_VERSION = "1.15.0"
ZONE = "Europe/Amsterdam"


# ------------------------------------------------------------------ bytes and signatures

def android_json(payload: dict) -> str:
    """kotlinx.serialization's JsonObject.toString(): insertion order, no spaces, raw UTF-8."""
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def ios_json(payload: dict) -> str:
    """JSONSerialization with .sortedKeys: sorted keys, no spaces, raw UTF-8, / written as \\/."""
    text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), sort_keys=True, allow_nan=False)
    # A / can only occur inside a string in JSON text, so this touches nothing else.
    return text.replace("/", "\\/")


def sign(secret: str, body: str | bytes) -> str:
    """X-Signature: sha256= and the lowercase hex of HMAC-SHA256(secret as UTF-8, body as UTF-8)."""
    data = body if isinstance(body, bytes) else body.encode("utf-8")
    return "sha256=" + hmac.new(secret.encode("utf-8"), data, hashlib.sha256).hexdigest()


def epoch_ms(instant: str) -> int:
    return int(datetime.fromisoformat(instant.replace("Z", "+00:00")).timestamp() * 1000)


def seconds_between(start: str, end: str) -> int:
    return epoch_ms(end) // 1000 - epoch_ms(start) // 1000


def ios_derived_uuid(name: str) -> str:
    """The iOS app's uuid for a record HealthKit has none for (SleepSessionBuilder.derivedUuid)."""
    raw = bytearray(hashlib.sha256(name.encode("utf-8")).digest()[:16])
    raw[6] = (raw[6] & 0x0F) | 0x50
    raw[8] = (raw[8] & 0x3F) | 0x80
    return str(uuidlib.UUID(bytes=bytes(raw))).upper()


# ------------------------------------------------------------------ Android records

FITBIT = "com.fitbit.FitbitMobile"

STEPS = {"count": 412, "start_time": "2026-11-20T06:00:00Z", "end_time": "2026-11-20T07:00:00Z",
         "uuid": "eb52b2c4-e3f7-49f3-8f92-34ca86640305", "source": FITBIT}
STEPS_OLD = {"count": 3120, "start_time": "2026-11-18T12:00:00Z", "end_time": "2026-11-18T13:00:00Z",
             "uuid": "0d6f3b8e-71a2-4c59-b0e4-9a3c5d2f8e61", "source": FITBIT}


def android_stage(stage: str, start: str, end: str) -> dict:
    return {"stage": stage, "start_time": start, "end_time": end, "duration_seconds": seconds_between(start, end)}


def android_sleep(uuid: str, stages: list[dict]) -> dict:
    start, end = stages[0]["start_time"], stages[-1]["end_time"]
    return {"session_end_time": end, "duration_seconds": seconds_between(start, end),
            "uuid": uuid, "source": FITBIT, "stages": stages}


SLEEP = android_sleep("75efaf66-a70d-4f27-b6a8-ef6d529d4cbf", [
    android_stage("light", "2026-11-19T22:30:00Z", "2026-11-19T23:10:00Z"),
    android_stage("deep", "2026-11-19T23:10:00Z", "2026-11-20T00:40:00Z"),
    android_stage("light", "2026-11-20T00:40:00Z", "2026-11-20T02:55:00Z"),
    android_stage("rem", "2026-11-20T02:55:00Z", "2026-11-20T03:40:00Z"),
    android_stage("awake", "2026-11-20T03:40:00Z", "2026-11-20T03:50:00Z"),
    android_stage("light", "2026-11-20T03:50:00Z", "2026-11-20T05:20:00Z"),
    android_stage("rem", "2026-11-20T05:20:00Z", "2026-11-20T06:12:00Z"),
])

# A night Fitbit revises by deleting it and writing it again under the same client record id,
# which gives the same uuid: first as it stood at waking, then with its last stage longer.
REVISED_NIGHT = "3f0b6c1e-8d2a-4e7b-9c15-6a4e2d8b0f37"
NIGHT_FIRST = android_sleep(REVISED_NIGHT, [
    android_stage("light", "2026-11-20T23:05:00Z", "2026-11-21T01:00:00Z"),
    android_stage("deep", "2026-11-21T01:00:00Z", "2026-11-21T02:30:00Z"),
    android_stage("rem", "2026-11-21T02:30:00Z", "2026-11-21T05:45:00Z"),
])
NIGHT_REVISED = android_sleep(REVISED_NIGHT, [
    android_stage("light", "2026-11-20T23:05:00Z", "2026-11-21T01:00:00Z"),
    android_stage("deep", "2026-11-21T01:00:00Z", "2026-11-21T02:30:00Z"),
    android_stage("rem", "2026-11-21T02:30:00Z", "2026-11-21T06:20:00Z"),
])


def heart_rate(record: str, bpm: int, time: str) -> dict:
    # One Health Connect record holds many samples; each goes out as <record id>#<epoch ms>.
    return {"bpm": bpm, "time": time, "uuid": f"{record}#{epoch_ms(time)}", "source": FITBIT}


HR_RECORD = "708a76cb-45d3-45ea-9f8b-26d6d55d2692"
HR_1 = heart_rate(HR_RECORD, 61, "2026-11-20T06:58:00Z")
HR_2 = heart_rate(HR_RECORD, 64, "2026-11-20T06:59:00Z")
HR_3 = heart_rate(HR_RECORD, 66, "2026-11-20T07:00:00Z")

HR_DELETED_RECORD = "1c9e4a7d-2b53-4f0e-8a61-d7f2c3b9e504"
HR_D1 = heart_rate(HR_DELETED_RECORD, 88, "2026-11-20T10:02:00Z")
HR_D2 = heart_rate(HR_DELETED_RECORD, 91, "2026-11-20T10:03:00Z")

EXERCISE = {"type": "56", "name": "running", "title": "Evening run past the café",
            "start_time": "2026-11-19T17:05:00Z", "end_time": "2026-11-19T18:00:00Z",
            "duration_seconds": 3300, "uuid": "c2a91f4e-6b0d-4d83-a7e5-15f8b9c3d260",
            "source": "com.strava", "kcal": 612.4, "meters": 10240.0}

CRONOMETER = "com.cronometer.android.gold"
MEAL = {"calories": 512.0, "protein_grams": 31.5, "carbs_grams": 48.0, "fat_grams": 19.2,
        "name": "Lentil soup", "meal_type": "lunch", "dietary_fibre_g": 11.4,
        "start_time": "2026-11-20T11:30:00Z", "end_time": "2026-11-20T11:30:00Z",
        "uuid": "abde87cd-1097-47ca-a262-0fdfe0a0b795", "source": CRONOMETER}
# Cronometer edits a meal by deleting it and inserting a new one, under a new uuid.
MEAL_EDITED = {**MEAL, "calories": 604.0, "carbs_grams": 61.0,
               "uuid": "5e2c7b90-3f41-4a8d-b6c2-e09d1f4a7b38"}

DT_17 = {"date": "2026-11-17", "steps": 7311, "distance_meters": 5302.8, "active_calories": 341.9,
         "total_calories": 2201.4, "floors_climbed": 6.0}
DT_18 = {"date": "2026-11-18", "steps": 9874, "distance_meters": 7120.0, "active_calories": 498.4,
         "total_calories": 2390.1, "floors_climbed": 14.0}
DT_19 = {"date": "2026-11-19", "steps": 12043, "distance_meters": 10988.2, "active_calories": 901.7,
         "total_calories": 2788.3, "floors_climbed": 9.0}
# Today's entry is a running total: each sync carries a higher one.
DT_20_A = {"date": "2026-11-20", "steps": 1204, "distance_meters": 911.6, "active_calories": 58.2,
           "total_calories": 702.9, "floors_climbed": 1.0}
DT_20_B = {"date": "2026-11-20", "steps": 1530, "distance_meters": 1158.3, "active_calories": 74.6,
           "total_calories": 771.5, "floors_climbed": 1.0}
DT_20_C = {"date": "2026-11-20", "steps": 1611, "distance_meters": 1219.0, "active_calories": 79.1,
           "total_calories": 790.2, "floors_climbed": 1.0}
DT_20_D = {"date": "2026-11-20", "steps": 4890, "distance_meters": 3702.5, "active_calories": 233.0,
           "total_calories": 1388.6, "floors_climbed": 3.0}
DT_21 = {"date": "2026-11-21", "steps": 214, "distance_meters": 160.1, "active_calories": 9.8,
         "total_calories": 571.0}


def diag(raw: int, filtered: int, raw_min: str | None, raw_max: str | None, modified: str | None,
         low: str | None, high: str | None, last_sync: str, read_from: str) -> dict:
    return {"permission_granted": True, "page_count": 1, "raw_record_count": raw,
            "raw_min_time": raw_min, "raw_max_time": raw_max, "raw_latest_modified_time": modified,
            "filtered_record_count": filtered, "min_time": low, "max_time": high,
            "last_sync": last_sync, "error": None, "own_records_skipped": 0,
            "read_from": read_from, "lookback_gap_from": None}


def android_health(timestamp: str, sequence: int, *, extra: dict | None = None,
                   deleted: list[dict] | None = None, buckets: dict | None = None,
                   resolutions: dict | None = None, totals: list[dict] | None = None,
                   records: dict | None = None, diagnostics: dict | None = None) -> str:
    """A Health Connect payload, in the order HealthSyncManager.buildJsonPayload writes it."""
    payload: dict = {"timestamp": timestamp, "timezone": ZONE, "app_version": ANDROID_VERSION,
                     "source": "health_connect", "sequence": sequence}
    payload.update(extra or {})
    if deleted:
        payload["deleted_records"] = deleted
    payload.update(buckets or {})
    if resolutions:
        payload["_resolutions"] = resolutions
    if totals:
        payload["daily_totals"] = totals
    payload.update(records or {})
    if diagnostics is not None:
        payload["_diagnostics"] = diagnostics
    return android_json(payload)


SYNC_1842 = android_health(
    "2026-11-20T07:15:02.481Z", 1842,
    totals=[DT_18, DT_19, DT_20_A],
    records={"steps": [STEPS], "sleep": [SLEEP], "heart_rate": [HR_1, HR_2], "exercise": [EXERCISE]},
    diagnostics={
        "steps": diag(96, 1, "2026-11-13T07:00:00Z", "2026-11-20T06:00:00Z", "2026-11-20T07:01:12.904Z",
                      "2026-11-20T06:00:00Z", "2026-11-20T06:00:00Z", "2026-11-20T06:46:30.112Z",
                      "2026-11-13T06:46:30.112Z"),
        "sleep": diag(7, 1, "2026-11-13T22:41:00Z", "2026-11-19T22:30:00Z", "2026-11-20T06:20:41.377Z",
                      "2026-11-19T22:30:00Z", "2026-11-19T22:30:00Z", "2026-11-20T06:46:30.112Z",
                      "2026-11-13T06:46:30.112Z"),
        "heart_rate": diag(2210, 2, "2026-11-13T06:47:00Z", "2026-11-20T06:59:00Z", "2026-11-20T07:01:12.904Z",
                           "2026-11-20T06:58:00Z", "2026-11-20T06:59:00Z", "2026-11-20T06:46:30.112Z",
                           "2026-11-13T06:46:30.112Z"),
        "exercise": diag(4, 1, "2026-11-14T08:10:00Z", "2026-11-19T17:05:00Z", "2026-11-19T18:02:51.020Z",
                         "2026-11-19T17:05:00Z", "2026-11-19T17:05:00Z", "2026-11-19T16:31:04.875Z",
                         "2026-11-12T16:31:04.875Z"),
    },
)

# The next sync: Fitbit added a sample to the heart rate record, so the whole record goes out
# again and HR_1 and HR_2 arrive a second time.
SYNC_1843 = android_health(
    "2026-11-20T07:30:01.907Z", 1843,
    totals=[DT_18, DT_19, DT_20_B],
    records={"heart_rate": [HR_1, HR_2, HR_3]},
    diagnostics={
        "steps": diag(97, 0, "2026-11-13T07:00:00Z", "2026-11-20T07:00:00Z", "2026-11-20T07:01:12.904Z",
                      None, None, "2026-11-20T07:15:02.481Z", "2026-11-13T06:46:30.112Z"),
        "sleep": diag(7, 0, "2026-11-13T22:41:00Z", "2026-11-19T22:30:00Z", "2026-11-20T06:20:41.377Z",
                      None, None, "2026-11-20T07:15:02.481Z", "2026-11-13T06:46:30.112Z"),
        "heart_rate": diag(2211, 3, "2026-11-13T06:47:00Z", "2026-11-20T07:00:00Z", "2026-11-20T07:16:40.006Z",
                           "2026-11-20T06:58:00Z", "2026-11-20T07:00:00Z", "2026-11-20T07:15:02.481Z",
                           "2026-11-13T06:46:30.112Z"),
        "exercise": diag(4, 0, "2026-11-14T08:10:00Z", "2026-11-19T17:05:00Z", "2026-11-19T18:02:51.020Z",
                         None, None, "2026-11-20T07:15:02.481Z", "2026-11-12T16:31:04.875Z"),
    },
)

MEAL_DIAG = diag(3, 1, "2026-11-19T07:45:00Z", "2026-11-20T11:30:00Z", "2026-11-20T11:41:09.554Z",
                 "2026-11-20T11:30:00Z", "2026-11-20T11:30:00Z", "2026-11-20T10:15:00.640Z",
                 "2026-11-13T10:15:00.640Z")

SYNC_2101 = android_health(
    "2026-11-20T11:45:00.208Z", 2101,
    totals=[DT_18, DT_19, DT_20_C],
    records={"heart_rate": [HR_D1, HR_D2], "nutrition": [MEAL]},
    diagnostics={
        "heart_rate": diag(14, 2, "2026-11-20T10:02:00Z", "2026-11-20T10:03:00Z", "2026-11-20T10:04:31.118Z",
                           "2026-11-20T10:02:00Z", "2026-11-20T10:03:00Z", "2026-11-20T10:15:00.640Z",
                           "2026-11-13T10:15:00.640Z"),
        "nutrition": MEAL_DIAG,
    },
)

# The meal was edited in Cronometer: the old uuid is named as deleted, the new one rides along.
SYNC_2102 = android_health(
    "2026-11-20T12:00:03.771Z", 2102,
    deleted=[{"type": "nutrition", "uuid": MEAL["uuid"]}],
    totals=[DT_18, DT_19, DT_20_D],
    records={"nutrition": [MEAL_EDITED]},
    diagnostics={
        "nutrition": diag(3, 1, "2026-11-19T07:45:00Z", "2026-11-20T11:30:00Z", "2026-11-20T11:58:47.213Z",
                          "2026-11-20T11:30:00Z", "2026-11-20T11:30:00Z", "2026-11-20T11:45:00.208Z",
                          "2026-11-13T10:15:00.640Z"),
    },
)

# Nothing changed but a deletion: a deletion payload, with no records, totals or diagnostics.
# A heart rate deletion names the record, whose samples went out as <record id>#<epoch ms>.
DELETION_2103 = android_health(
    "2026-11-20T12:15:00.054Z", 2103,
    deleted=[{"type": "heart_rate", "uuid": HR_DELETED_RECORD}],
)

NIGHT_3001 = android_health(
    "2026-11-21T06:00:04.330Z", 3001,
    totals=[DT_19, DT_20_D, DT_21],
    records={"sleep": [NIGHT_FIRST]},
    diagnostics={"sleep": diag(8, 1, "2026-11-14T22:41:00Z", "2026-11-20T23:05:00Z", "2026-11-21T05:51:20.902Z",
                               "2026-11-20T23:05:00Z", "2026-11-20T23:05:00Z", "2026-11-20T12:15:00.054Z",
                               "2026-11-14T06:46:30.112Z")},
)
NIGHT_DELETED_3002 = android_health(
    "2026-11-21T06:15:01.611Z", 3002,
    deleted=[{"type": "sleep", "uuid": REVISED_NIGHT}],
)
NIGHT_3003 = android_health(
    "2026-11-21T06:30:02.145Z", 3003,
    totals=[DT_19, DT_20_D, DT_21],
    records={"sleep": [NIGHT_REVISED]},
    diagnostics={"sleep": diag(8, 1, "2026-11-14T22:41:00Z", "2026-11-20T23:05:00Z", "2026-11-21T06:24:13.488Z",
                               "2026-11-20T23:05:00Z", "2026-11-20T23:05:00Z", "2026-11-21T06:15:01.611Z",
                               "2026-11-14T06:46:30.112Z")},
)

# A backfill of 30 days, started at 2026-11-20T07:40:12.330Z: ten windows of 72 hours, oldest
# first. The ninth held nothing; the tenth went out in two payloads.
BACKFILL_START = "2026-11-20T07:40:12.330Z"


def window(start: str, end: str, complete: bool) -> dict:
    return {"backfill": True, "window_start": start, "window_end": end, "window_complete": complete}


# A window reads every type the sync reads, so the empty one names all four in _diagnostics.
BACKFILL_EMPTY = android_health(
    "2026-11-20T07:40:19.006Z", 1850,
    extra=window("2026-11-14T07:40:12.330Z", "2026-11-17T07:40:12.330Z", True),
    diagnostics={kind: diag(0, 0, None, None, None, None, None, "2026-11-20T07:30:01.907Z",
                            "2026-11-14T07:40:12.330Z")
                 for kind in ("steps", "sleep", "heart_rate", "exercise")},
)
BACKFILL_TOTALS = [DT_17, DT_18, DT_19, DT_20_B]
BACKFILL_PART_1 = android_health(
    "2026-11-20T07:40:20.512Z", 1851,
    extra=window("2026-11-17T07:40:12.330Z", BACKFILL_START, False),
    totals=BACKFILL_TOTALS,
    records={"steps": [STEPS_OLD, STEPS]},
    diagnostics={"steps": diag(70, 70, "2026-11-17T08:00:00Z", "2026-11-20T06:00:00Z", "2026-11-20T07:01:12.904Z",
                               "2026-11-17T08:00:00Z", "2026-11-20T06:00:00Z", "2026-11-20T07:30:01.907Z",
                               "2026-11-17T07:40:12.330Z")},
)
BACKFILL_PART_2 = android_health(
    "2026-11-20T07:40:22.087Z", 1852,
    extra=window("2026-11-17T07:40:12.330Z", BACKFILL_START, True),
    totals=BACKFILL_TOTALS,
    records={"sleep": [SLEEP], "heart_rate": [HR_1, HR_2, HR_3], "exercise": [EXERCISE]},
    diagnostics={
        "sleep": diag(3, 3, "2026-11-17T22:52:00Z", "2026-11-19T22:30:00Z", "2026-11-20T06:20:41.377Z",
                      "2026-11-19T22:30:00Z", "2026-11-19T22:30:00Z", "2026-11-20T07:30:01.907Z",
                      "2026-11-17T07:40:12.330Z"),
        "heart_rate": diag(3, 3, "2026-11-20T06:58:00Z", "2026-11-20T07:00:00Z", "2026-11-20T07:16:40.006Z",
                           "2026-11-20T06:58:00Z", "2026-11-20T07:00:00Z", "2026-11-20T07:30:01.907Z",
                           "2026-11-17T07:40:12.330Z"),
        "exercise": diag(1, 1, "2026-11-19T17:05:00Z", "2026-11-19T17:05:00Z", "2026-11-19T18:02:51.020Z",
                         "2026-11-19T17:05:00Z", "2026-11-19T17:05:00Z", "2026-11-20T07:30:01.907Z",
                         "2026-11-17T07:40:12.330Z"),
    },
)

SCREEN_DAY_20 = {
    "date": "2026-11-20", "total_screen_time_minutes": 6,
    "apps": [{"package": "com.whatsapp", "name": "WhatsApp", "minutes": 6, "last_used": "2026-11-20T06:59:40.118Z"}],
    "slot_minutes": 15,
    "slots": [{"start": "2026-11-20T07:45:00+01:00", "minutes": 6.5,
               "apps": [{"package": "com.whatsapp", "minutes": 6.2}, {"package": "org.mozilla.firefox", "minutes": 0.3}]}],
}
SCREEN_DAY_19 = {
    "date": "2026-11-19", "total_screen_time_minutes": 26,
    "apps": [
        {"package": "com.google.android.youtube", "name": "YouTube", "minutes": 21, "last_used": "2026-11-19T22:27:00Z"},
        {"package": "com.whatsapp", "name": "WhatsApp", "minutes": 5, "last_used": "2026-11-19T22:29:31.402Z"},
    ],
    "slot_minutes": 15,
    "slots": [
        {"start": "2026-11-19T22:00:00+01:00", "minutes": 14.1,
         "apps": [{"package": "com.google.android.youtube", "minutes": 12.0}, {"package": "com.whatsapp", "minutes": 2.1}]},
        {"start": "2026-11-19T23:15:00+01:00", "minutes": 12.4,
         "apps": [{"package": "com.google.android.youtube", "minutes": 9.1}, {"package": "com.whatsapp", "minutes": 3.3}]},
    ],
}
SCREEN_TIME = android_json({
    "timestamp": "2026-11-20T07:15:04.112Z", "timezone": ZONE, "app_version": ANDROID_VERSION,
    "device": "Google Pixel 8", "source": "screen_time", "sequence": 1844,
    "screen_time": [SCREEN_DAY_20, SCREEN_DAY_19],
})

# The app is reinstalled on the same phone. Its counter starts again at 1, and its first sync
# reads the last days again, so it repeats a record the receiver holds.
STEPS_LATER = {"count": 2318, "start_time": "2026-11-20T08:00:00Z", "end_time": "2026-11-20T09:00:00Z",
               "uuid": "9a4f2c71-0d3e-4b86-a5c9-3e7b1f0d2a64", "source": FITBIT}
STEPS_LATEST = {"count": 640, "start_time": "2026-11-20T09:00:00Z", "end_time": "2026-11-20T09:30:00Z",
                "uuid": "41c8e0b2-6f7a-4d15-9b3e-c2a6d8f04e17", "source": FITBIT}
DT_20_E = {"date": "2026-11-20", "steps": 5208, "distance_meters": 3943.1, "active_calories": 247.9,
           "total_calories": 1430.6, "floors_climbed": 3.0}
DT_20_F = {"date": "2026-11-20", "steps": 5848, "distance_meters": 4428.7, "active_calories": 278.2,
           "total_calories": 1497.3, "floors_climbed": 3.0}
REINSTALL_1 = android_health(
    "2026-11-20T09:30:05.112Z", 1,
    totals=[DT_18, DT_19, DT_20_E],
    records={"steps": [STEPS, STEPS_LATER]},
    diagnostics={"steps": diag(99, 2, "2026-11-13T09:00:00Z", "2026-11-20T08:00:00Z", "2026-11-20T09:02:44.310Z",
                               "2026-11-20T06:00:00Z", "2026-11-20T08:00:00Z", "2026-11-13T09:30:05.112Z",
                               "2026-11-13T09:30:05.112Z")},
)
REINSTALL_2 = android_health(
    "2026-11-20T09:45:00.877Z", 2,
    totals=[DT_18, DT_19, DT_20_F],
    records={"steps": [STEPS_LATEST]},
    diagnostics={"steps": diag(100, 1, "2026-11-13T09:00:00Z", "2026-11-20T09:00:00Z", "2026-11-20T09:31:52.006Z",
                               "2026-11-20T09:00:00Z", "2026-11-20T09:00:00Z", "2026-11-20T09:30:05.112Z",
                               "2026-11-13T09:30:05.112Z")},
)

# No app sends a protocol field today. These two show what a receiver does when one arrives:
# a body of a later major version is refused, a later 1.x minor is read as 1.x.
PROTOCOL_2 = android_health(
    "2026-11-20T07:15:02.481Z", 1842, extra={"protocol": "2.0"},
    totals=[DT_18, DT_19, DT_20_A], records={"steps": [STEPS]},
)
STEPS_1_1 = {**STEPS, "added_in_1_1": 7}
PROTOCOL_1_1 = android_health(
    "2026-11-20T07:15:02.481Z", 1842, extra={"protocol": "1.1", "added_in_1_1": {"note": "unknown to 1.0"}},
    totals=[DT_18, DT_19, DT_20_A], records={"steps": [STEPS_1_1]},
)

ANDROID_PING = android_json({
    "test": True, "message": "Test ping from Life Dashboard", "timestamp": "2026-11-20T12:00:00.517Z",
    "app_version": ANDROID_VERSION, "source": "health_connect", "writeback": {"answer": "body"},
})


# ------------------------------------------------------------------ heartbeat and writeback

# A heartbeat: what an Android phone with Receive switched on posts to the Receive address when a
# sync has nothing to send. A writeback block and nothing to act on: no sequence, no timezone.
WRITEBACK = {"protocol": 1, "types": ["weight"], "history": False, "answer": "body", "ack": [], "failed": []}
HEARTBEAT = android_json({"timestamp": "2026-11-20T07:45:00.336Z", "app_version": ANDROID_VERSION,
                          "source": "health_connect", "writeback": WRITEBACK})


def to_receive_address(body: str) -> str:
    """The same payload as the Receive address gets it: with the writeback block at the end."""
    return android_json({**json.loads(body), "writeback": WRITEBACK})


# A deletion payload to that address. The block does not make it a heartbeat.
DELETION_2103_RECEIVE = to_receive_address(DELETION_2103)


# ------------------------------------------------------------------ buckets

GARMIN = "com.garmin.android.apps.connectmobile"


def measured(start: str, end: str, count: int, avg: float, low: float, high: float, sources: list[str]) -> dict:
    """A bucket of a measured series, as ResolutionPayload.bucketJson writes it. Never complete."""
    return {"bucket_start": start, "bucket_end": end, "sample_count": count, "avg": avg, "min": low, "max": high,
            "sources": sources}


def accumulated(start: str, end: str, count: int, total: float, sources: list[str], complete: bool) -> dict:
    bucket = {"bucket_start": start, "bucket_end": end, "sample_count": count, "total": total, "sources": sources}
    return {**bucket, "complete": True} if complete else bucket


# The user set heart rate to one value per minute and steps to one per hour.
RESOLUTIONS = {"heart_rate": "1m", "steps": "1h"}
HR_0858 = measured("2026-11-20T08:58:00Z", "2026-11-20T08:59:00Z", 4, 70.5, 68.0, 74.0, [FITBIT])
HR_0859 = measured("2026-11-20T08:59:00Z", "2026-11-20T09:00:00Z", 2, 72.0, 71.0, 73.0, [FITBIT])
STEPS_07 = accumulated("2026-11-20T07:00:00Z", "2026-11-20T08:00:00Z", 5, 1200.0, [FITBIT], True)
STEPS_08 = accumulated("2026-11-20T08:00:00Z", "2026-11-20T09:00:00Z", 3, 840.0, [FITBIT], True)
# A watch uploads later: two more heart rate samples in a minute that was sent already, and steps
# in two hours that were. The app could read the whole of the second hour again, not of the first.
HR_0859_MORE = measured("2026-11-20T08:59:00Z", "2026-11-20T09:00:00Z", 2, 75.0, 74.0, 76.0, [GARMIN])
STEPS_07_MORE = accumulated("2026-11-20T07:00:00Z", "2026-11-20T08:00:00Z", 1, 60.0, [GARMIN], False)
STEPS_08_WHOLE = accumulated("2026-11-20T08:00:00Z", "2026-11-20T09:00:00Z", 4, 910.0, [FITBIT, GARMIN], True)
# What a receiver holds after both: a bucket without complete is added to the stored window, one
# with complete replaces it.
HR_0859_BOTH = measured("2026-11-20T08:59:00Z", "2026-11-20T09:00:00Z", 4, 73.5, 71.0, 76.0, [FITBIT, GARMIN])
STEPS_07_BOTH = accumulated("2026-11-20T07:00:00Z", "2026-11-20T08:00:00Z", 6, 1260.0, [FITBIT, GARMIN], False)

BUCKETS_1846 = android_health(
    "2026-11-20T09:15:02.118Z", 1846,
    buckets={"heart_rate": [HR_0858, HR_0859], "steps": [STEPS_07, STEPS_08]}, resolutions=RESOLUTIONS,
    totals=[DT_18, DT_19, DT_20_E],
    diagnostics={
        "steps": diag(104, 8, "2026-11-13T09:00:00Z", "2026-11-20T08:55:00Z", "2026-11-20T09:01:10.220Z",
                      "2026-11-20T07:00:00Z", "2026-11-20T08:55:00Z", "2026-11-20T09:00:01.004Z",
                      "2026-11-13T06:46:30.112Z"),
        "heart_rate": diag(2330, 6, "2026-11-13T06:47:00Z", "2026-11-20T08:59:40Z", "2026-11-20T09:01:10.220Z",
                           "2026-11-20T08:58:05Z", "2026-11-20T08:59:40Z", "2026-11-20T09:00:01.004Z",
                           "2026-11-13T06:46:30.112Z"),
    },
)
BUCKETS_1847 = android_health(
    "2026-11-20T09:30:01.640Z", 1847,
    buckets={"heart_rate": [HR_0859_MORE], "steps": [STEPS_07_MORE, STEPS_08_WHOLE]}, resolutions=RESOLUTIONS,
    totals=[DT_18, DT_19, DT_20_F],
    diagnostics={
        "steps": diag(106, 2, "2026-11-13T09:00:00Z", "2026-11-20T08:55:00Z", "2026-11-20T09:21:44.870Z",
                      "2026-11-20T07:40:00Z", "2026-11-20T08:20:00Z", "2026-11-20T09:15:02.118Z",
                      "2026-11-13T06:46:30.112Z"),
        "heart_rate": diag(2332, 2, "2026-11-13T06:47:00Z", "2026-11-20T08:59:50Z", "2026-11-20T09:21:44.870Z",
                           "2026-11-20T08:59:20Z", "2026-11-20T08:59:50Z", "2026-11-20T09:15:02.118Z",
                           "2026-11-13T06:46:30.112Z"),
    },
)


# ------------------------------------------------------------------ fields left out

# Strava renames the run. The app ran out of time to ask for its energy and distance in this sync,
# so the same uuid goes out without kcal and meters: unknown, not gone.
EXERCISE_RENAMED = {**{k: v for k, v in EXERCISE.items() if k not in ("kcal", "meters")}, "title": "Evening run"}
SYNC_1845 = android_health(
    "2026-11-20T07:45:03.220Z", 1845,
    totals=[DT_18, DT_19, DT_20_C],
    records={"exercise": [EXERCISE_RENAMED]},
    diagnostics={"exercise": diag(4, 1, "2026-11-14T08:10:00Z", "2026-11-19T17:05:00Z", "2026-11-20T07:38:15.730Z",
                                  "2026-11-19T17:05:00Z", "2026-11-19T17:05:00Z", "2026-11-20T07:30:01.907Z",
                                  "2026-11-12T16:31:04.875Z")},
)

# Screen Time: today and yesterday always carry slots, an older day only until they were delivered.
SCREEN_DAY_18 = {
    "date": "2026-11-18", "total_screen_time_minutes": 9,
    "apps": [{"package": "org.mozilla.firefox", "name": "Firefox", "minutes": 9, "last_used": "2026-11-18T19:14:02.660Z"}],
    "slot_minutes": 15,
    "slots": [{"start": "2026-11-18T20:00:00+01:00", "minutes": 9.4,
               "apps": [{"package": "org.mozilla.firefox", "minutes": 9.4}]}],
}
SCREEN_DAY_18_NO_SLOTS = {k: v for k, v in SCREEN_DAY_18.items() if k not in ("slot_minutes", "slots")}
# The user moves the hour at which a day starts, and the use of the 17th now counts toward the 16th.
SCREEN_DAY_17 = {
    "date": "2026-11-17", "total_screen_time_minutes": 4,
    "apps": [{"package": "com.whatsapp", "name": "WhatsApp", "minutes": 4, "last_used": "2026-11-18T01:12:40.300Z"}],
    "slot_minutes": 15,
    "slots": [{"start": "2026-11-18T02:00:00+01:00", "minutes": 4.6, "apps": [{"package": "com.whatsapp", "minutes": 4.6}]}],
}
SCREEN_DAY_17_UNUSED = {"date": "2026-11-17", "total_screen_time_minutes": 0, "apps": [], "slot_minutes": 15, "slots": []}
SCREEN_DAY_20_LATER = {
    "date": "2026-11-20", "total_screen_time_minutes": 19,
    "apps": [{"package": "com.whatsapp", "name": "WhatsApp", "minutes": 11, "last_used": "2026-11-20T08:21:07.905Z"},
             {"package": "org.mozilla.firefox", "name": "Firefox", "minutes": 8, "last_used": "2026-11-20T08:14:30.012Z"}],
    "slot_minutes": 15,
    "slots": [{"start": "2026-11-20T07:45:00+01:00", "minutes": 6.5,
               "apps": [{"package": "com.whatsapp", "minutes": 6.2}, {"package": "org.mozilla.firefox", "minutes": 0.3}]},
              {"start": "2026-11-20T09:00:00+01:00", "minutes": 13.1,
               "apps": [{"package": "org.mozilla.firefox", "minutes": 8.0}, {"package": "com.whatsapp", "minutes": 5.1}]}],
}


def screen_time(timestamp: str, sequence: int, days: list[dict]) -> str:
    return android_json({"timestamp": timestamp, "timezone": ZONE, "app_version": ANDROID_VERSION,
                         "device": "Google Pixel 8", "source": "screen_time", "sequence": sequence,
                         "screen_time": days})


SCREEN_TIME_1848 = screen_time("2026-11-20T07:16:04.112Z", 1848,
                               [SCREEN_DAY_20, SCREEN_DAY_19, SCREEN_DAY_18, SCREEN_DAY_17])
SCREEN_TIME_1849 = screen_time("2026-11-20T08:31:02.845Z", 1849,
                               [SCREEN_DAY_20_LATER, SCREEN_DAY_19, SCREEN_DAY_18_NO_SLOTS, SCREEN_DAY_17_UNUSED])


# ------------------------------------------------------------------ a replay after a reinstall

# The app is installed again three days after it deleted a night. Its counter starts at 1, and its
# first sync reads the last days again.
DT_22 = {"date": "2026-11-22", "steps": 8102, "distance_meters": 6033.9, "active_calories": 402.5,
         "total_calories": 2260.8, "floors_climbed": 7.0}
DT_23 = {"date": "2026-11-23", "steps": 10377, "distance_meters": 7790.2, "active_calories": 511.3,
         "total_calories": 2402.6, "floors_climbed": 11.0}
DT_24 = {"date": "2026-11-24", "steps": 902, "distance_meters": 668.4, "active_calories": 41.7,
         "total_calories": 688.1}
STEPS_24 = {"count": 902, "start_time": "2026-11-24T07:00:00Z", "end_time": "2026-11-24T08:00:00Z",
            "uuid": "c7d21b5a-9e04-4f3a-8b16-0a5f3e9d7c42", "source": FITBIT}


def new_install(sleep: list[dict]) -> str:
    """The first sync of the new install, with the night it read again, if any."""
    return android_health(
        "2026-11-24T08:10:05.402Z", 1,
        totals=[DT_22, DT_23, DT_24],
        records={"steps": [STEPS_24], **({"sleep": sleep} if sleep else {})},
        diagnostics={"steps": diag(88, 1, "2026-11-17T08:00:00Z", "2026-11-24T07:00:00Z", "2026-11-24T08:02:11.540Z",
                                   "2026-11-24T07:00:00Z", "2026-11-24T07:00:00Z", "2026-11-17T08:10:05.402Z",
                                   "2026-11-17T08:10:05.402Z")},
    )


NEW_INSTALL = new_install([])
NEW_INSTALL_NIGHT_AGAIN = new_install([NIGHT_REVISED])  # Fitbit wrote the deleted night again
NEW_INSTALL_NIGHT_HELD = new_install([NIGHT_FIRST])  # the night was never deleted, and is read again
NEW_INSTALL_DELETES = android_health(
    "2026-11-24T08:25:01.117Z", 2,
    deleted=[{"type": "sleep", "uuid": REVISED_NIGHT}],
)


# ------------------------------------------------------------------ bodies no sender may write

STEPS_SYNC = android_health(
    "2026-11-20T07:15:02.481Z", 1842,
    totals=[DT_18, DT_19, DT_20_A], records={"steps": [STEPS]},
)
RUN_SYNC = android_health(
    "2026-11-20T07:15:02.481Z", 1842,
    totals=[DT_18, DT_19, DT_20_A], records={"exercise": [EXERCISE]},
)
# The bytes EF BB BF in front of the body. The signature covers them.
WITH_BOM = b"\xef\xbb\xbf" + STEPS_SYNC.encode("utf-8")
# The title written in Latin-1 instead of UTF-8: one byte, 0xE9, that is not UTF-8.
NOT_UTF8 = RUN_SYNC.encode("utf-8").replace("café".encode("utf-8"), "café".encode("latin-1"))
NOT_A_NUMBER = [RUN_SYNC.replace('"kcal":612.4', '"kcal":' + word) for word in ("NaN", "Infinity", "-Infinity")]
CUT_OFF = STEPS_SYNC[:STEPS_SYNC.index('"end_time"')]
PROTOCOL_NULL = android_health(
    "2026-11-20T07:15:02.481Z", 1842, extra={"protocol": None},
    totals=[DT_18, DT_19, DT_20_A], records={"steps": [STEPS]},
)


# ------------------------------------------------------------------ another sender

# Not a Life Dashboard app: a sender with a source of its own, under a name it controls. It writes
# JSON its own way, here with spaces, and says which measure its heart rate variability is.
OTHER_SOURCE = "com.example.healthapp"
OTHER_STEPS = {"uuid": "b6f0c1de-52a7-4e0b-9c3d-7f1a2e4d8c90", "count": 950,
               "start_time": "2026-11-20T09:00:00Z", "end_time": "2026-11-20T10:00:00Z", "source": "Example Band 2"}
OTHER_HRV = {"uuid": "2a9d4f07-c1b3-4e56-a8f0-5d7e3b1c9a24", "heart_rate_variability_millis": 38.0,
             "method": "sdnn", "time": "2026-11-20T03:40:00Z", "source": "Example Band 2"}
# Without method, which such a sender may not leave out: nothing says which measure it is.
OTHER_HRV_PLAIN = {k: v for k, v in OTHER_HRV.items() if k != "method"}
OTHER_DAY = {"date": "2026-11-20", "steps": 4890}
OTHER_SYNC = json.dumps({
    "timestamp": "2026-11-20T10:05:00Z", "timezone": ZONE, "app_version": "0.4.2", "source": OTHER_SOURCE,
    "sequence": 17, "daily_totals": [OTHER_DAY], "steps": [OTHER_STEPS],
    "heart_rate_variability": [OTHER_HRV],
}, ensure_ascii=False, allow_nan=False)
OTHER_SYNC_NO_METHOD = OTHER_SYNC.replace('"method": "sdnn", ', "")
assert OTHER_SYNC_NO_METHOD != OTHER_SYNC

# The same sender with heart rate variability as one value per quarter of an hour. A bucket says its
# method like a record does, from specification 1.3.
OTHER_HRV_BUCKET = {"bucket_start": "2026-11-20T03:30:00Z", "bucket_end": "2026-11-20T03:45:00Z", "sample_count": 3,
                    "avg": 38.4, "min": 35.0, "max": 42.1, "method": "sdnn"}
OTHER_HRV_BUCKET_PLAIN = {k: v for k, v in OTHER_HRV_BUCKET.items() if k != "method"}
# And with a run. The type of an exercise from a sender with a source of its own is a canonical
# name (exercise-types.md), never a platform's code.
OTHER_RUN = {"uuid": "7d2e9a41-b60c-4f18-8e3d-0a5c6b1f4d92", "type": "running", "start_time": "2026-11-20T06:10:00Z",
             "end_time": "2026-11-20T06:40:00Z", "duration_seconds": 1800, "kcal": 301.5, "meters": 5020.0,
             "source": "Example Band 2"}


def other_sync(**keys: object) -> str:
    return json.dumps({"timestamp": "2026-11-20T10:05:00Z", "timezone": ZONE, "app_version": "0.4.2",
                       "source": OTHER_SOURCE, "sequence": 17, **keys}, ensure_ascii=False, allow_nan=False)


OTHER_SYNC_HRV_BUCKETS = other_sync(heart_rate_variability=[OTHER_HRV_BUCKET], _resolutions={"heart_rate_variability": "15m"})
OTHER_SYNC_HRV_BUCKETS_NO_METHOD = other_sync(heart_rate_variability=[OTHER_HRV_BUCKET_PLAIN],
                                              _resolutions={"heart_rate_variability": "15m"})
OTHER_SYNC_RUN = other_sync(daily_totals=[OTHER_DAY], exercise=[OTHER_RUN])
OTHER_SYNC_RUN_CODE = other_sync(daily_totals=[OTHER_DAY], exercise=[{**OTHER_RUN, "type": "56", "name": "running"}])
OTHER_SYNC_RUN_OWN_WORD = other_sync(daily_totals=[OTHER_DAY], exercise=[{**OTHER_RUN, "type": "jogging"}])
OTHER_SYNC_RUN_IPHONE_WORD = other_sync(daily_totals=[OTHER_DAY], exercise=[{**OTHER_RUN, "type": "hiit"}])
OTHER_SYNC_RUN_OTHER = other_sync(daily_totals=[OTHER_DAY],
                                  exercise=[{**OTHER_RUN, "type": "other_workout", "com.example.healthapp.activity": "plogging"}])

# A payload of an Android version before 1.18.0, which had no sequence yet.
STEPS_BEFORE_SEQUENCE = {"count": 77, "start_time": "2026-11-20T07:00:00Z", "end_time": "2026-11-20T07:20:00Z",
                         "uuid": "5d0e7a34-b8c1-4f62-9a07-e3c4d1f8b526", "source": FITBIT}
NO_SEQUENCE = android_json({
    "timestamp": "2026-11-20T07:20:44.090Z", "timezone": ZONE, "app_version": "1.17.0", "source": "health_connect",
    "daily_totals": [DT_18, DT_19, DT_20_A], "steps": [STEPS_BEFORE_SEQUENCE],
})


# ------------------------------------------------------------------ a payload of an earlier install

# An install counts to 49 and 50. Payload 50 is built at 09:15 and does not arrive: the old phone
# still holds it in its outbox, or it is a captured request that is sent again. At 18:00 the app is
# installed again and its first payload, sequence 1, arrives. Then 50 arrives. By sequence it would
# win every conflict; it was built before the new install began, so its timestamp decides (R38).
DT_25 = {"date": "2026-11-25", "steps": 9120, "distance_meters": 6790.4, "active_calories": 455.0,
         "total_calories": 2333.2, "floors_climbed": 8.0}
DT_26_AT_49 = {"date": "2026-11-26", "steps": 800, "distance_meters": 600.2, "active_calories": 38.1,
               "total_calories": 690.4, "floors_climbed": 1.0}
DT_26_AT_50 = {"date": "2026-11-26", "steps": 1000, "distance_meters": 751.9, "active_calories": 47.6,
               "total_calories": 712.3, "floors_climbed": 1.0}
DT_26_NEW = {"date": "2026-11-26", "steps": 5000, "distance_meters": 3760.5, "active_calories": 238.4,
             "total_calories": 1611.7, "floors_climbed": 4.0}
STEPS_26_A = {"count": 800, "start_time": "2026-11-26T08:00:00Z", "end_time": "2026-11-26T09:00:00Z",
              "uuid": "6b1f0d3a-92c4-4e57-8a10-4d7e2c9b5f31", "source": FITBIT}
STEPS_26_B = {"count": 200, "start_time": "2026-11-26T09:00:00Z", "end_time": "2026-11-26T09:15:00Z",
              "uuid": "e2a47c90-5d18-4b63-9f02-7c1b8e3d6a45", "source": FITBIT}
STEPS_26_C = {"count": 4000, "start_time": "2026-11-26T09:15:00Z", "end_time": "2026-11-26T18:00:00Z",
              "uuid": "0c9d5e21-7a3b-4f84-b6e7-91d2f4a8c063", "source": FITBIT}
# A meal that its app edits in place: the same uuid with new content, once before the reinstall
# and once after it.
MEAL_26 = {"calories": 430.0, "protein_grams": 22.0, "carbs_grams": 51.0, "fat_grams": 14.5,
           "name": "Oatmeal with banana", "meal_type": "breakfast",
           "start_time": "2026-11-26T07:30:00Z", "end_time": "2026-11-26T07:30:00Z",
           "uuid": "d81b6f24-3e9a-4c70-a5d2-6f0e1b7c9a38", "source": CRONOMETER}
MEAL_26_AT_50 = {**MEAL_26, "calories": 455.0, "carbs_grams": 56.0}
MEAL_26_NEW = {**MEAL_26, "calories": 510.0, "carbs_grams": 58.0, "name": "Oatmeal with banana and honey"}
OLD_49_TIME, OLD_50_TIME, NEW_1_TIME = "2026-11-26T09:00:02.114Z", "2026-11-26T09:15:01.870Z", "2026-11-26T18:00:07.530Z"


def old_install_49() -> str:
    return android_health(OLD_49_TIME, 49, totals=[DT_25, DT_26_AT_49], records={"steps": [STEPS_26_A]})


def old_install_50(timestamp: str = OLD_50_TIME) -> str:
    return android_health(timestamp, 50, totals=[DT_25, DT_26_AT_50], records={"steps": [STEPS_26_B]})


def new_install_1(timestamp: str = NEW_1_TIME) -> str:
    """The first payload of the new install. Its first sync reads the day again."""
    return android_health(timestamp, 1, totals=[DT_25, DT_26_NEW], records={"steps": [STEPS_26_A, STEPS_26_C]})


OLD_49, OLD_50, NEW_1 = old_install_49(), old_install_50(), new_install_1()
# The same three payloads around one record instead of one day.
OLD_49_MEAL = android_health(OLD_49_TIME, 49, totals=[DT_25], records={"nutrition": [MEAL_26]})
OLD_50_MEAL = android_health(OLD_50_TIME, 50, totals=[DT_25], records={"nutrition": [MEAL_26_AT_50]})
NEW_1_MEAL = android_health(NEW_1_TIME, 1, totals=[DT_25], records={"nutrition": [MEAL_26_NEW]})
OLD_50_DELETES_MEAL = android_health(OLD_50_TIME, 50, deleted=[{"type": "nutrition", "uuid": MEAL_26["uuid"]}])

# The grammar of a time (payload.md, Times): RFC 3339 with a capital T, Z or an offset with a colon,
# and a fraction of 0 to 9 digits. Each form stands in for the timestamp of the new install's
# payload. Read as the instant it names, the payload shows a new install and its day stays. A form
# outside the grammar is a missing time: the payload is not taken for a new install, its sequence 1
# loses against 49, and payload 50 decides the day. Every refused form would name an instant after
# 09:15 if a looser parser read it, so a receiver that reads it ends with the other day.
TIME_FORMS = [
    ("time-z-whole-seconds", "2026-11-26T18:00:07Z", True, "Z and no fraction, as the iOS app writes a time"),
    ("time-offset-zero", "2026-11-26T18:00:07+00:00", True, "the offset +00:00, the same instant as Z"),
    ("time-offset-negative", "2026-11-26T13:00:07-05:00", True, "the offset -05:00: 13:00 there is 18:00 in UTC"),
    ("time-fraction-3-digits", "2026-11-26T18:00:07.530Z", True, "a fraction of 3 digits, as the Android app writes a time"),
    ("time-fraction-6-digits", "2026-11-26T18:00:07.530118Z", True, "a fraction of 6 digits"),
    ("time-fraction-9-digits", "2026-11-26T18:00:07.530118306Z", True, "a fraction of 9 digits, the most the grammar has"),
    ("time-fraction-10-digits", "2026-11-26T18:00:07.5301183061Z", False, "a fraction of 10 digits: one more than the grammar has, "
     "and it is not cut off"),
    ("time-lowercase-t", "2026-11-26t18:00:07Z", False, "a lower case t. RFC 3339 allows it; this grammar has the capital only"),
    ("time-lowercase-z", "2026-11-26T18:00:07z", False, "a lower case z. RFC 3339 allows it; this grammar has the capital only"),
    ("time-space-for-t", "2026-11-26 18:00:07Z", False, "a space where the T belongs, which RFC 3339 mentions and its grammar "
     "does not have"),
    ("time-without-zone", "2026-11-26T18:00:07", False, "no Z and no offset: a local time, which names no instant"),
    ("time-leap-second", "2026-12-31T23:59:60Z", False, "a second 60. RFC 3339 has it for a leap second; this grammar stops at 59, "
     "as the clocks the apps read do"),
    ("time-hour-24", "2026-11-26T24:00:00Z", False, "an hour 24, which ISO 8601 had for the end of a day and RFC 3339 does not"),
    ("time-date-only", "2026-11-27", False, "a date without a time"),
    ("time-offset-without-colon", "2026-11-26T19:00:07+0100", False, "an offset without a colon, which ISO 8601 has and "
     "RFC 3339 does not"),
]
# When the new install's payload arrives in those cases, whatever a receiver makes of its timestamp.
TIME_FORM_ARRIVES = "2026-11-26T18:00:09Z"
# Two times that differ in the ninth digit of the fraction: payload 50 built one nanosecond before
# the new install began. A receiver that keeps a time as a floating-point number calls them equal.
NEW_1_NANOSECOND = new_install_1("2026-11-26T18:00:07.530118306Z")
OLD_50_NANOSECOND_BEFORE = old_install_50("2026-11-26T18:00:07.530118305Z")


# ------------------------------------------------------------------ a sequence that is none

# sequence is a whole number from 0 to 2^53 - 1, and anything else is read as no sequence (R31).
# After sync 1843 a payload with such a value arrives, built at 07:40, and then sync 1844, built at
# 07:35. Read as missing, the value orders nothing: the day of 1844 replaces the stored one. Read
# as a number, it makes 1844 a late payload, or the payload itself a new install, and the day of
# 07:40 stays.
STEPS_ODD = {"count": 31, "start_time": "2026-11-20T07:30:00Z", "end_time": "2026-11-20T07:40:00Z",
             "uuid": "7e3a1c58-4b9d-4f06-a2e1-8c5d0b7f6a19", "source": FITBIT}
STEPS_1844 = {"count": 12, "start_time": "2026-11-20T07:30:00Z", "end_time": "2026-11-20T07:35:00Z",
              "uuid": "b05d9e17-6c2a-4831-9d4f-3a7e1c8b2f60", "source": FITBIT}
DT_20_ODD = {**DT_20_B, "steps": 1561}
DT_20_AT_1844 = {**DT_20_B, "steps": 1542}
SYNC_1844 = android_health("2026-11-20T07:35:02.640Z", 1844, totals=[DT_18, DT_19, DT_20_AT_1844],
                           records={"steps": [STEPS_1844]})


def odd_sequence(value: object) -> str:
    return android_health("2026-11-20T07:40:03.115Z", value, totals=[DT_18, DT_19, DT_20_ODD],
                          records={"steps": [STEPS_ODD]})


ODD_SEQUENCES = [
    ("sequence-too-large", 2 ** 53, "one more than the largest whole number every JSON parser reads exactly"),
    ("sequence-with-a-fraction", 1850.5, "not a whole number"),
    ("sequence-as-text", "1850", "a string"),
    ("sequence-negative", -1, "below 0"),
    ("sequence-as-boolean", True, "not a number"),
]


# ------------------------------------------------------------------ bodies no parser may read differently

def with_field(body: str, field: str) -> str:
    """An Android body with one more top-level field, written as given."""
    return body[:-1] + "," + field + "}"


def nested(levels: int, open_: str = "[", close: str = "]", inner: str = "") -> str:
    """A value whose arrays or objects go that many levels deep."""
    return open_ * levels + inner + close * levels


# The body's own object is level 1, so 63 arrays inside it reach level 64, the deepest a receiver
# reads. The innermost holds a string full of brackets, which are text and count for nothing.
DEEPEST_READ = with_field(STEPS_SYNC, '"deep":' + nested(63, inner='"[[[{{{ \\" ]"'))
TOO_DEEP = [with_field(STEPS_SYNC, '"deep":' + nested(64)),
            with_field(STEPS_SYNC, '"deep":' + nested(64, '{"a":', "}", "1"))]
assert json.loads(DEEPEST_READ)["steps"] == [STEPS]

# Half a surrogate pair in a JSON string, as an escape: in a value, the second half alone, the two
# halves the wrong way round, and in a name. None of them is text that can be written as UTF-8.
LONE_SURROGATES = [RUN_SYNC.replace("past the café", "\\ud83c"), RUN_SYNC.replace("past the café", "\\udfc3"),
                   RUN_SYNC.replace("past the café", "\\udfc3\\ud83c"), with_field(STEPS_SYNC, '"\\ud83c":1')]
assert all(body not in (RUN_SYNC, STEPS_SYNC) for body in LONE_SURROGATES)
# Both halves, in order, are one character: a runner. A sender may write it as two escapes.
EXERCISE_RUNNER = {**EXERCISE, "title": "Evening run 🏃"}
RUNNER_SYNC = android_health(
    "2026-11-20T07:15:02.481Z", 1842,
    totals=[DT_18, DT_19, DT_20_A], records={"exercise": [EXERCISE_RUNNER]},
).replace("🏃", "\\ud83c\\udfc3")
assert json.loads(RUNNER_SYNC)["exercise"] == [EXERCISE_RUNNER] and "🏃" not in RUNNER_SYNC

# A number that no finite double holds: with an exponent, negative, and as 401 digits in a row.
BEYOND_A_DOUBLE = [RUN_SYNC.replace('"kcal":612.4', '"kcal":' + number)
                   for number in ("1e400", "-1e400", "1" + "0" * 400)]


# ------------------------------------------------------------------ heart rate variability

# Android's figure is RMSSD and the iPhone's SDNN, under one key. A record can say which in
# method; one that does not is read by the payload's source. What is stored is the record as it
# arrived either way.
HRV = {"heart_rate_variability_millis": 42.5, "time": "2026-11-20T03:10:00Z",
       "uuid": "f3a8d2c6-4b17-4e90-8d5a-6c1e9b3f7a02", "source": FITBIT}
HRV_NAMED = {"heart_rate_variability_millis": 47.1, "method": "rmssd", "time": "2026-11-20T03:15:00Z",
             "uuid": "84e1b6f9-3c5d-4a27-b0e8-d2f7a4c19b53", "source": FITBIT}
SYNC_HRV = android_health(
    "2026-11-20T07:15:02.481Z", 1842,
    totals=[DT_18, DT_19, DT_20_A],
    records={"heart_rate_variability": [HRV, HRV_NAMED]},
    diagnostics={"heart_rate_variability": diag(40, 2, "2026-11-13T23:10:00Z", "2026-11-20T03:15:00Z",
                                                "2026-11-20T06:20:41.377Z", "2026-11-20T03:10:00Z",
                                                "2026-11-20T03:15:00Z", "2026-11-20T06:46:30.112Z",
                                                "2026-11-13T06:46:30.112Z")},
)
# The user set heart rate variability to one value per quarter of an hour. The app's bucket has no
# method, like its records: it is read by the payload's source.
HRV_BUCKET = measured("2026-11-20T03:00:00Z", "2026-11-20T03:15:00Z", 2, 44.8, 42.5, 47.1, [FITBIT])
SYNC_HRV_BUCKETS = android_health(
    "2026-11-20T07:15:02.481Z", 1842,
    buckets={"heart_rate_variability": [HRV_BUCKET]}, resolutions={"heart_rate_variability": "15m"},
    totals=[DT_18, DT_19, DT_20_A],
    diagnostics={"heart_rate_variability": diag(40, 2, "2026-11-13T23:10:00Z", "2026-11-20T03:15:00Z",
                                                "2026-11-20T06:20:41.377Z", "2026-11-20T03:10:00Z",
                                                "2026-11-20T03:15:00Z", "2026-11-20T06:46:30.112Z",
                                                "2026-11-13T06:46:30.112Z")},
)


# ------------------------------------------------------------------ iOS records

WATCH = "Alex’s Apple Watch"
IPHONE = "Alex’s iPhone"

IOS_STEPS = {"count": 1234, "end_time": "2026-11-20T07:00:00Z", "source": IPHONE,
             "start_time": "2026-11-20T06:00:00Z", "uuid": "5B7A0C2E-8F3D-4B1A-9C6E-2D4F8A1B3C5D"}
IOS_HEART_RATE = {"bpm": 58, "source": WATCH, "time": "2026-11-20T06:40:12Z",
                  "uuid": "9E3D1A7B-4C2F-4E8A-B5D6-1F0C7A9E2B84"}
IOS_EXERCISE = {"duration_seconds": 1800, "end_time": "2026-11-19T16:30:00Z", "kcal": 215.37, "meters": 3012.5,
                "source": WATCH, "start_time": "2026-11-19T16:00:00Z", "type": "walking",
                "uuid": "D4A1F7C2-0B6E-4F93-8E2D-7C5B1A9F3E06"}
IOS_DAYLIGHT = {"end_time": "2026-11-19T13:20:00Z", "minutes": 12.5, "source": WATCH,
                "start_time": "2026-11-19T13:05:00Z", "uuid": "2F8C6B1D-9A4E-4D07-B3F5-E6A2C8D0B917"}
IOS_STEADINESS = {"classification": "ok", "end_time": "2026-11-19T00:00:00Z", "percentage": 92.4,
                  "source": IPHONE, "start_time": "2026-11-12T00:00:00Z",
                  "uuid": "7C0E5A3B-1D9F-4B62-A8E4-3F6D2B0C9A51"}
IOS_WRIST = {"celsius": 35.62, "end_time": "2026-11-20T05:58:00Z", "source": WATCH,
             "start_time": "2026-11-19T22:14:00Z", "uuid": "B1E9D3F6-5C2A-4E7B-9D08-4A6F1C3E8B25"}
IOS_BREATHING = {"count": 6.24, "end_time": "2026-11-20T05:58:00Z", "source": WATCH,
                 "start_time": "2026-11-19T22:14:00Z", "uuid": "5B0C6E0E-3D1B-4D53-9C55-0F4D2B7C9A11"}
SCALE = "Alex’s scale"
IOS_BMI = {"kilograms_per_square_meter": 23.4, "source": SCALE, "time": "2026-11-20T06:12:00Z",
           "uuid": "3E7A9C1F-6B2D-4F80-A5E3-9D1C7B4F2A68"}
IOS_WAIST = {"meters": 0.84, "source": IPHONE, "time": "2026-11-20T06:15:00Z",
             "uuid": "C8B2F5D1-7E4A-4C39-9B06-2A5E8D1F7C43"}


def ios_stage(stage: str, start: str, end: str, uuid: str, source: str = WATCH) -> dict:
    return {"duration_seconds": seconds_between(start, end), "end_time": end, "source": source,
            "stage": stage, "start_time": start, "uuid": uuid}


IOS_STAGES = [
    ios_stage("in_bed", "2026-11-19T22:05:00Z", "2026-11-20T06:05:00Z", "0A4C7E21-6F3B-4D98-A2C5-8E1B9D7F3064", IPHONE),
    ios_stage("light", "2026-11-19T22:14:00Z", "2026-11-19T23:02:00Z", "3D6F9B14-2E8A-4C57-B1D0-7A3E5C9F2B68"),
    ios_stage("deep", "2026-11-19T23:02:00Z", "2026-11-20T00:21:00Z", "8B2E4D70-5A1C-4F36-9E8B-0D7C3A6F1E92"),
    ios_stage("light", "2026-11-20T00:21:00Z", "2026-11-20T03:12:00Z", "E5C1A8F3-7D4B-4209-86A1-2F9E0B4D7C35"),
    ios_stage("rem", "2026-11-20T03:12:00Z", "2026-11-20T04:03:00Z", "61F0B9D2-3C7E-4A85-9B4D-5E8A2C1F0D73"),
    ios_stage("awake", "2026-11-20T04:03:00Z", "2026-11-20T04:09:00Z", "C7A3E6B9-8F2D-4E10-A5C7-9B1D4F6E2A08"),
    ios_stage("light", "2026-11-20T04:09:00Z", "2026-11-20T05:58:00Z", "4E8D2A6C-0B9F-4371-8D2E-6C4A1F9B3E57"),
]
# The night grows at the end: a stage added after it was sent sends the whole night again.
IOS_LATE_STAGE = ios_stage("rem", "2026-11-20T05:58:00Z", "2026-11-20T06:31:00Z",
                           "F2B7D0E4-6A3C-4B18-9F5E-1D8C7A2B4E69")


def ios_sleep(stages: list[dict]) -> dict:
    start = min(s["start_time"] for s in stages)
    end = max(s["end_time"] for s in stages)
    earliest = min(stages, key=lambda s: (s["start_time"], s["uuid"]))
    return {"duration_seconds": seconds_between(start, end), "session_end_time": end, "source": WATCH,
            "stages": stages, "uuid": ios_derived_uuid("sleep-session:" + earliest["uuid"])}


IOS_SLEEP = ios_sleep(IOS_STAGES)
IOS_SLEEP_LONGER = ios_sleep(IOS_STAGES + [IOS_LATE_STAGE])

IOS_RINGS_19 = {"date": "2026-11-19", "exercise_goal_minutes": 30, "exercise_minutes": 41, "move_goal_kcal": 500,
                "move_kcal": 538.27, "stand_goal_hours": 12, "stand_hours": 11}
IOS_RINGS_20 = {"date": "2026-11-20", "exercise_goal_minutes": 30, "exercise_minutes": 0, "move_goal_kcal": 500,
                "move_kcal": 38.4, "stand_goal_hours": 12, "stand_hours": 1}
IOS_DT_18 = {"active_calories": 402.11, "date": "2026-11-18", "distance_meters": 5120.4, "floors_climbed": 8,
             "steps": 7020, "time_in_daylight_minutes": 41.2, "total_calories": 2105.73}
IOS_DT_19 = {"active_calories": 538.27, "date": "2026-11-19", "distance_meters": 6210.4, "floors_climbed": 14,
             "steps": 8421, "time_in_daylight_minutes": 73.6, "total_calories": 2231.5}
IOS_DT_20 = {"active_calories": 38.4, "date": "2026-11-20", "distance_meters": 911.25, "floors_climbed": 1,
             "steps": 1234, "total_calories": 612.08}
IOS_DT_20_LATER = {**IOS_DT_20, "active_calories": 61.9, "distance_meters": 1490.7, "steps": 2006,
                   "total_calories": 680.33}

IOS_SYNC_42 = ios_json({
    "timestamp": "2026-11-20T07:20:11Z", "timezone": ZONE, "app_version": IOS_VERSION,
    "source": "healthkit_ios", "sequence": 42,
    "daily_totals": [IOS_DT_18, IOS_DT_19, IOS_DT_20],
    "activity_rings": [IOS_RINGS_19, IOS_RINGS_20],
    "steps": [IOS_STEPS], "heart_rate": [IOS_HEART_RATE], "sleep": [IOS_SLEEP], "exercise": [IOS_EXERCISE],
    "time_in_daylight": [IOS_DAYLIGHT], "walking_steadiness": [IOS_STEADINESS],
    "sleeping_wrist_temperature": [IOS_WRIST], "breathing_disturbances": [IOS_BREATHING],
})
IOS_SYNC_BODY = ios_json({
    "timestamp": "2026-11-20T07:21:30Z", "timezone": ZONE, "app_version": "1.16.0",
    "source": "healthkit_ios", "sequence": 44,
    "steps": [IOS_STEPS], "body_mass_index": [IOS_BMI], "waist_circumference": [IOS_WAIST],
})
IOS_SYNC_43 = ios_json({
    "timestamp": "2026-11-20T07:35:40Z", "timezone": ZONE, "app_version": IOS_VERSION,
    "source": "healthkit_ios", "sequence": 43,
    "daily_totals": [IOS_DT_18, IOS_DT_19, IOS_DT_20_LATER],
    "sleep": [IOS_SLEEP_LONGER],
})

IOS_HRV = {"heart_rate_variability_millis": 61.2, "source": WATCH, "time": "2026-11-20T03:12:00Z",
           "uuid": "A6D0F3B8-2E5C-4179-9B4A-7C1E8D5F0B36"}
IOS_SYNC_HRV = ios_json({
    "timestamp": "2026-11-20T07:20:11Z", "timezone": ZONE, "app_version": IOS_VERSION,
    "source": "healthkit_ios", "sequence": 42,
    "daily_totals": [IOS_DT_18, IOS_DT_19, IOS_DT_20],
    "heart_rate_variability": [IOS_HRV],
})

IOS_PING = ios_json({
    "test": True, "message": "Test ping from Life Dashboard", "timestamp": "2026-11-20T12:00:00Z",
    "app_version": IOS_VERSION, "source": "healthkit_ios", "writeback": {"answer": "body"},
})


def ios_deletion(timestamp: str, sequence: int, deleted: list[tuple[str, str]]) -> str:
    """A deletions-only payload (HealthSyncManager.postDeletionsOnly): no records, no daily_totals."""
    return ios_json({"timestamp": timestamp, "timezone": ZONE, "app_version": IOS_VERSION,
                     "source": "healthkit_ios", "sequence": sequence,
                     "deleted_records": [{"type": kind, "uuid": uuid} for kind, uuid in deleted]})


# On iOS a sleep deletion names a stage, not the night, and the night is not sent again for it.
IOS_IN_BED, IOS_AWAKE = IOS_STAGES[0], IOS_STAGES[5]
IOS_DELETE_AWAKE = ios_deletion("2026-11-20T08:02:37Z", 44, [("heart_rate", IOS_HEART_RATE["uuid"]),
                                                             ("sleep", IOS_AWAKE["uuid"])])
IOS_SLEEP_WITHOUT_AWAKE = {**IOS_SLEEP, "stages": [s for s in IOS_STAGES if s is not IOS_AWAKE]}

# The earliest stage is deleted. When a stage is added later, the app builds the night again
# from what is left, and the night's uuid, derived from its earliest stage, is a new one.
IOS_DELETE_IN_BED = ios_deletion("2026-11-20T08:02:37Z", 44, [("sleep", IOS_IN_BED["uuid"])])
IOS_SLEEP_NEW_UUID = ios_sleep(IOS_STAGES[1:] + [IOS_LATE_STAGE])
IOS_SYNC_45 = ios_json({
    "timestamp": "2026-11-20T08:17:50Z", "timezone": ZONE, "app_version": IOS_VERSION,
    "source": "healthkit_ios", "sequence": 45,
    "daily_totals": [IOS_DT_18, IOS_DT_19, IOS_DT_20_LATER],
    "sleep": [IOS_SLEEP_NEW_UUID],
})

# A night the iOS app splits in two: a stage that starts more than an hour after the end of the
# stage before it starts a new session, also when the iPhone's in_bed spans the gap. The two
# sessions overlap and arrive in one payload; both are kept.
IOS_SPLIT_FIRST = ios_sleep([
    ios_stage("in_bed", "2026-11-18T21:00:00Z", "2026-11-19T06:00:00Z", "A3D9F0B6-2C8E-4F17-9B5A-6E1C4D7A0F28", IPHONE),
    ios_stage("light", "2026-11-18T22:00:00Z", "2026-11-18T22:30:00Z", "5E1B7C3A-9D4F-4062-8A7E-B2C0F6D91E43"),
])
IOS_SPLIT_SECOND = ios_sleep([
    ios_stage("deep", "2026-11-18T23:45:00Z", "2026-11-19T01:00:00Z", "C6F2A8D4-1B9E-47C3-A05D-3E7B9F2C6A18"),
    ios_stage("light", "2026-11-19T01:00:00Z", "2026-11-19T05:30:00Z", "7B4E0D96-3A2C-4F81-9E6B-D5C1A8F4E072"),
    ios_stage("rem", "2026-11-19T05:30:00Z", "2026-11-19T06:10:00Z", "E09A5C27-6F3D-4B18-8C4E-1A7D2B9F5C60"),
])
IOS_SYNC_49 = ios_json({
    "timestamp": "2026-11-19T06:30:12Z", "timezone": ZONE, "app_version": IOS_VERSION,
    "source": "healthkit_ios", "sequence": 49,
    "sleep": [IOS_SPLIT_FIRST, IOS_SPLIT_SECOND],
})

# A period the iOS app builds from flow days (MenstruationPeriodBuilder), with a uuid derived from
# its first flow day. A flow day arrives as the local midnight it was logged for, in UTC. Here each
# flow sample starts and ends at that midnight; how long a sample lasts does not matter to the case.
def ios_flow(time: str, uuid: str) -> dict:
    return {"flow": "medium", "source": IPHONE, "time": time, "uuid": uuid}


def ios_period(flows: list[dict]) -> dict:
    first = min(flows, key=lambda f: (f["time"], f["uuid"]))
    return {"end_time": max(f["time"] for f in flows), "source": first["source"],
            "start_time": first["time"], "uuid": ios_derived_uuid("menstruation-period:" + first["uuid"])}


IOS_FLOWS = [ios_flow("2026-11-15T23:00:00Z", "6D2A9F14-0C7B-4E38-A1D5-93B0E7C24F86"),
             ios_flow("2026-11-16T23:00:00Z", "B83E1C50-7A2D-4F96-8C14-2E6F0D9A7B31")]
# A day before them is logged afterwards: the period's first day, and so its uuid, changes.
IOS_FLOW_EARLIER = ios_flow("2026-11-14T23:00:00Z", "0F7C3B92-5E1A-4D68-B2C7-4A9E8D1F6053")
IOS_PERIOD = ios_period(IOS_FLOWS)
IOS_PERIOD_LONGER = ios_period(IOS_FLOWS + [IOS_FLOW_EARLIER])
IOS_SYNC_47 = ios_json({
    "timestamp": "2026-11-17T07:12:40Z", "timezone": ZONE, "app_version": IOS_VERSION,
    "source": "healthkit_ios", "sequence": 47,
    "menstruation_flow": IOS_FLOWS, "menstruation_period": [IOS_PERIOD],
})
IOS_SYNC_48 = ios_json({
    "timestamp": "2026-11-17T20:41:09Z", "timezone": ZONE, "app_version": IOS_VERSION,
    "source": "healthkit_ios", "sequence": 48,
    "menstruation_flow": [IOS_FLOW_EARLIER], "menstruation_period": [IOS_PERIOD_LONGER],
})

# The distance query timed out: the app leaves distance_meters out of every day rather than
# send a figure that is too low.
IOS_TOTALS_NO_DISTANCE = [{k: v for k, v in day.items() if k != "distance_meters"}
                          for day in (IOS_DT_18, IOS_DT_19, IOS_DT_20_LATER)]
IOS_SYNC_46 = ios_json({
    "timestamp": "2026-11-20T08:32:04Z", "timezone": ZONE, "app_version": IOS_VERSION,
    "source": "healthkit_ios", "sequence": 46,
    "daily_totals": IOS_TOTALS_NO_DISTANCE,
})


# ------------------------------------------------------------------ a clock that is wrong

# 27 November. One phone, whose clock is wrong for a while, in three ways. The day total grows with
# every payload, and every payload carries one steps record that no other repeats.
def day_27(steps: int) -> dict:
    return {"date": "2026-11-27", "steps": steps, "distance_meters": round(steps * 0.75, 1),
            "active_calories": round(steps * 0.05, 1), "total_calories": round(600 + steps * 0.05, 1), "floors_climbed": 0.0}


def steps_27(count: int, start: str, end: str, uuid: str) -> dict:
    return {"count": count, "start_time": f"2026-11-27T{start}:00Z", "end_time": f"2026-11-27T{end}:00Z",
            "uuid": uuid, "source": FITBIT}


def sync_27(timestamp: str, sequence: int, steps: int, record: dict, **more: object) -> str:
    return android_health(timestamp, sequence, totals=[day_27(steps)], records={"steps": [record]}, **more)


# The clock of the phone says 2099 while payload 6 is built, and is right again for 7, 8 and 9.
# Payload 6 waits in the outbox and arrives after 7.
STEPS_27_A = steps_27(100, "07:30", "08:00", "3b7e9c12-5a4d-4f68-8e21-c0d9a6b4f715")
STEPS_27_B = steps_27(50, "07:00", "07:30", "9f2a6d40-1c8b-4e53-b7a9-2e4f8c1d0a36")
STEPS_27_C = steps_27(200, "08:00", "08:15", "c41d8e75-6b2f-4a90-9d3c-7a5e1f0b8c29")
STEPS_27_D = steps_27(100, "08:15", "08:30", "58e0b3a9-d7c6-4f12-a4e8-1b9c6d2f7e03")
AHEAD_7 = sync_27("2026-11-27T08:00:01.204Z", 7, 100, STEPS_27_A)
AHEAD_6_IN_2099 = sync_27("2099-01-01T00:00:03.511Z", 6, 50, STEPS_27_B)
AHEAD_8 = sync_27("2026-11-27T08:15:02.870Z", 8, 300, STEPS_27_C)
AHEAD_9 = sync_27("2026-11-27T08:30:01.655Z", 9, 400, STEPS_27_D)

# The app is installed again while the clock of the phone says 2099, and reads the day again. Then
# the clock is set right, and payload 2 deletes the meal that payload 1 carried.
MEAL_27 = {"calories": 380.0, "protein_grams": 18.0, "carbs_grams": 44.0, "fat_grams": 12.5,
           "name": "Yoghurt with granola", "meal_type": "breakfast",
           "start_time": "2026-11-27T07:40:00Z", "end_time": "2026-11-27T07:40:00Z",
           "uuid": "a6c3f1e8-0b9d-4d27-8f54-e1a7c2b6d930", "source": CRONOMETER}
STEPS_27_E = steps_27(800, "08:00", "09:00", "e07b4c26-9a1f-4d85-b3e2-6c8d0f5a1b47")
STEPS_27_F = steps_27(100, "09:00", "09:30", "1d5a9e63-4c7b-4f08-a2d6-8b3e7f1c9a50")
STEPS_27_G = steps_27(50, "09:30", "09:45", "7c2f0b84-e5a1-4d39-96c7-0a4d8e2b6f13")
WRONG_OLD_31 = android_health("2026-11-27T09:00:02.300Z", 31, totals=[day_27(800)],
                              records={"steps": [STEPS_27_E], "nutrition": [MEAL_27]})
WRONG_NEW_1_IN_2099 = android_health("2099-11-27T09:30:05.112Z", 1, totals=[day_27(900)],
                                     records={"steps": [STEPS_27_E, STEPS_27_F], "nutrition": [MEAL_27]})
WRONG_NEW_2 = android_health("2026-11-27T09:45:00.877Z", 2, deleted=[{"type": "nutrition", "uuid": MEAL_27["uuid"]}],
                             totals=[day_27(950)], records={"steps": [STEPS_27_G]})

# Payload 11 is built at 12:00 and waits in the outbox. Then the clock of the phone is set back an
# hour: payload 12 says 11:05 and arrives when the receiver's clock says 12:05, 11 arrives after
# it, and payload 13 says 11:20.
STEPS_27_H = steps_27(50, "11:30", "12:00", "b92e6a07-3f5c-4d18-8a4b-d6c1e9f20735")
STEPS_27_I = steps_27(150, "12:00", "12:05", "40a8d1f5-c62e-4b97-b0d3-5e7a9c3f1b68")
STEPS_27_J = steps_27(100, "12:05", "12:20", "d3f7b520-8e1a-4c64-9f2d-a0b6c4e8d179")
BACK_11 = sync_27("2026-11-27T12:00:00.412Z", 11, 50, STEPS_27_H)
BACK_12 = sync_27("2026-11-27T11:05:00.230Z", 12, 200, STEPS_27_I)
BACK_13 = sync_27("2026-11-27T11:20:01.008Z", 13, 300, STEPS_27_J)

# Fitbit writes the deleted night again, in a payload that says 05:30: the clock of the phone was
# set back an hour after the deletion of 06:15. The sequence still says which came last.
NIGHT_3003_CLOCK_BACK = android_health(
    "2026-11-21T05:30:02.145Z", 3003,
    totals=[DT_19, DT_20_D, DT_21],
    records={"sleep": [NIGHT_REVISED]},
)

# Two phones that send to one address, which R32 forbids: the old install goes on while a new one
# has started. Each counts its own steps and its own sequence.
STEPS_26_OTHER_A = {"count": 5000, "start_time": "2026-11-26T06:00:00Z", "end_time": "2026-11-26T09:10:00Z",
                    "uuid": "2e8c4a16-f0d7-4b53-a9e1-7c3b5d9f0e42", "source": GARMIN}
STEPS_26_OTHER_B = {"count": 200, "start_time": "2026-11-26T09:10:00Z", "end_time": "2026-11-26T09:25:00Z",
                    "uuid": "86b1d9e3-2a5f-4c70-8d46-f3e0a7c1b295", "source": GARMIN}
STEPS_26_D = {"count": 100, "start_time": "2026-11-26T09:15:00Z", "end_time": "2026-11-26T09:20:00Z",
              "uuid": "f5a0c7d2-1e96-4b38-a7c4-3d8b2e6f9a01", "source": FITBIT}
DT_26_OTHER_5200 = {**DT_26_NEW, "steps": 5200, "distance_meters": 3910.9}
DT_26_AT_51 = {**DT_26_AT_50, "steps": 1100, "distance_meters": 827.1}
OTHER_PHONE_1 = android_health("2026-11-26T09:10:05.300Z", 1, totals=[DT_26_NEW], records={"steps": [STEPS_26_OTHER_A]})
OTHER_PHONE_2 = android_health("2026-11-26T09:25:05.120Z", 2, totals=[DT_26_OTHER_5200], records={"steps": [STEPS_26_OTHER_B]})
OLD_51 = android_health("2026-11-26T09:20:01.640Z", 51, totals=[DT_25, DT_26_AT_51], records={"steps": [STEPS_26_D]})

# Buckets across a reinstall. The old install sent the hour from 08:00 with 20 steps and went on
# to payload 50, which does not arrive. A watch uploads, the app is installed again, and its first
# payload sends that hour whole with 500 steps and a minute of heart rate. Then payload 50 arrives.
HR_26_0858 = measured("2026-11-26T08:58:00Z", "2026-11-26T08:59:00Z", 4, 70.5, 68.0, 74.0, [FITBIT])
HR_26_0859_NEW = measured("2026-11-26T08:59:00Z", "2026-11-26T09:00:00Z", 4, 73.5, 71.0, 76.0, [FITBIT, GARMIN])
HR_26_0859_OLD = measured("2026-11-26T08:59:00Z", "2026-11-26T09:00:00Z", 2, 72.0, 71.0, 73.0, [FITBIT])
HR_26_0910 = measured("2026-11-26T09:10:00Z", "2026-11-26T09:11:00Z", 3, 66.0, 64.0, 69.0, [FITBIT])
STEPS_26_08_AT_49 = accumulated("2026-11-26T08:00:00Z", "2026-11-26T09:00:00Z", 1, 15.0, [FITBIT], True)
STEPS_26_08_AT_50 = accumulated("2026-11-26T08:00:00Z", "2026-11-26T09:00:00Z", 2, 20.0, [FITBIT], True)
STEPS_26_08_NEW = accumulated("2026-11-26T08:00:00Z", "2026-11-26T09:00:00Z", 9, 500.0, [FITBIT, GARMIN], True)
OLD_49_BUCKETS = android_health(OLD_49_TIME, 49, buckets={"heart_rate": [HR_26_0858], "steps": [STEPS_26_08_AT_49]},
                                resolutions=RESOLUTIONS, totals=[DT_25, DT_26_AT_49])
OLD_50_BUCKETS = android_health(OLD_50_TIME, 50, buckets={"heart_rate": [HR_26_0859_OLD, HR_26_0910], "steps": [STEPS_26_08_AT_50]},
                                resolutions=RESOLUTIONS, totals=[DT_25, DT_26_AT_50])
NEW_1_BUCKETS = android_health(NEW_1_TIME, 1, buckets={"heart_rate": [HR_26_0859_NEW], "steps": [STEPS_26_08_NEW]},
                               resolutions=RESOLUTIONS, totals=[DT_25, DT_26_NEW])

# A whole window from a late payload of the same install. A watch uploads, and sync 1861 sends the
# hour from 08:00 again, whole, with 500 steps, and two more samples for the minute from 09:10.
# Sync 1860, built a quarter of an hour before it with the hour as it stood then, arrives after it.
HR_0910_FIRST = measured("2026-11-20T09:10:00Z", "2026-11-20T09:11:00Z", 3, 66.0, 64.0, 69.0, [FITBIT])
HR_0910_MORE = measured("2026-11-20T09:10:00Z", "2026-11-20T09:11:00Z", 2, 71.0, 70.0, 72.0, [GARMIN])
HR_0910_BOTH = measured("2026-11-20T09:10:00Z", "2026-11-20T09:11:00Z", 5, 68.0, 64.0, 72.0, [GARMIN, FITBIT])
STEPS_08_AT_1860 = accumulated("2026-11-20T08:00:00Z", "2026-11-20T09:00:00Z", 2, 20.0, [FITBIT], True)
STEPS_08_AT_1861 = accumulated("2026-11-20T08:00:00Z", "2026-11-20T09:00:00Z", 9, 500.0, [FITBIT, GARMIN], True)
BUCKETS_1860 = android_health("2026-11-20T09:16:02.118Z", 1860, buckets={"heart_rate": [HR_0910_FIRST], "steps": [STEPS_08_AT_1860]},
                              resolutions=RESOLUTIONS, totals=[DT_18, DT_19, DT_20_E])
BUCKETS_1861 = android_health("2026-11-20T09:31:01.440Z", 1861, buckets={"heart_rate": [HR_0910_MORE], "steps": [STEPS_08_AT_1861]},
                              resolutions=RESOLUTIONS, totals=[DT_18, DT_19, DT_20_F])

# One name twice in one object. JSON's grammar allows it and parsers differ on which of the two
# they keep, so two programs that read the same signed bytes see two payloads: at the top, inside
# a record, with one of the two written with an escape, and in an object a receiver does not read.
NAME_TWICE = [STEPS_SYNC.replace('"sequence":1842', '"sequence":1842,"sequence":1843'),
              STEPS_SYNC.replace('"count":412', '"count":412,"count":0'),
              with_field(STEPS_SYNC, '"\\u0073ource":"screen_time"'),
              with_field(STEPS_SYNC, '"added_later":{"a":{"b":1,"b":2}}')]
assert all(body != STEPS_SYNC and isinstance(json.loads(body), dict) for body in NAME_TWICE)


# ------------------------------------------------------------------ cases

def ok(body: str, secret: str = SECRET) -> dict:
    return {"body": body, "signature": sign(secret, body), "expect": {"status": 200, "signature": "valid"}}


def refused(body: str, signature: str | None, why: str) -> dict:
    return {"body": body, "signature": signature, "expect": {"status": 401, "signature": why}}


def invalid(body: str | bytes, status: int, level: str | None = None) -> dict:
    """A correctly signed body that no conforming sender writes. Bytes that are not UTF-8 cannot be a
    JSON string, and a byte order mark would be easy to lose in one, so those go in body_base64.
    level "should" marks a status that is a SHOULD in a case whose state is a MUST."""
    request = {"body_base64": base64.b64encode(body).decode("ascii")} if isinstance(body, bytes) else {"body": body}
    return {**request, "signature": sign(SECRET, body), "valid": False,
            "expect": {"status": status, **({"status_level": level} if level else {}), "signature": "valid"}}


def at(clock: str, request: dict) -> dict:
    """A request that arrives when the receiver's clock says this, where that is not one second after
    the payload was built or after the request before it."""
    return {**request, "clock": clock}


CLOCK_FORM = "%Y-%m-%dT%H:%M:%SZ"
# The moment a request arrives when nothing in it or before it says when: after every timestamp in the vectors.
NO_TIME = "2026-11-28T12:00:00Z"


def built(request: dict) -> int | None:
    """The whole second after a payload was built, when its timestamp is a time in UTC with Z."""
    try:
        timestamp = json.loads(request["body"])["timestamp"]
        return int(datetime.strptime(timestamp[:19] + "+0000", "%Y-%m-%dT%H:%M:%S%z").timestamp()) + 1 \
            if timestamp[19:20] in "Z." and timestamp.endswith("Z") else None
    except (KeyError, TypeError, ValueError):
        return None


def with_clocks(case: dict) -> dict:
    """The case with a clock on every request: a second or two after the payload was built, and at least
    one second after the request before it. A timestamp that lies years ahead needs a clock given by hand."""
    requests, last = [], None
    for request in case["requests"]:
        if "clock" in request:
            now = int(datetime.strptime(request["clock"].replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z").timestamp())
        else:
            made = built(request)
            assert made is None or made < 1_800_000_000, f"{case['name']}: give the clock of a payload built in the future"
            arrived = [second + 1 for second in (made, last) if second is not None]
            now = max(arrived) if arrived else int(datetime.strptime(NO_TIME.replace("Z", "+0000"), "%Y-%m-%dT%H:%M:%S%z").timestamp())
        last = now
        clock = datetime.fromtimestamp(now, tz=timezone.utc).strftime(CLOCK_FORM)
        requests.append({**{k: v for k, v in request.items() if k not in ("clock", "expect")}, "clock": clock,
                         "expect": request["expect"]})
    return {**case, "requests": requests}


def state(records: list[tuple[str, dict]] = (), days: list[tuple[str, dict]] = (),
          buckets: list[tuple[str, dict]] = ()) -> dict:
    """What a receiver holds after a case: records by type and uuid, days by key and date, buckets by
    type and bucket_start."""
    out: dict = {"records": {}, "days": {}, "buckets": {}}
    for kind, record in records:
        out["records"].setdefault(kind, {})[record["uuid"]] = record
    for kind, day in days:
        out["days"].setdefault(kind, {})[day["date"]] = day
    for kind, bucket in buckets:
        out["buckets"].setdefault(kind, {})[bucket["bucket_start"]] = bucket
    return out


def each(kind: str, items: list[dict]) -> list[tuple[str, dict]]:
    return [(kind, item) for item in items]


SYNC_1842_RECORDS = (each("steps", [STEPS]) + each("sleep", [SLEEP]) + each("heart_rate", [HR_1, HR_2])
                     + each("exercise", [EXERCISE]))
# What a receiver holds when the new install's payload decided the day, and when payload 50 did.
NEW_INSTALL_DECIDES = state(each("steps", [STEPS_26_A, STEPS_26_B, STEPS_26_C]), each("daily_totals", [DT_25, DT_26_NEW]))
PAYLOAD_50_DECIDES = state(each("steps", [STEPS_26_A, STEPS_26_B, STEPS_26_C]), each("daily_totals", [DT_25, DT_26_AT_50]))
IOS_42_RECORDS = (each("steps", [IOS_STEPS]) + each("heart_rate", [IOS_HEART_RATE]) + each("exercise", [IOS_EXERCISE])
                  + each("time_in_daylight", [IOS_DAYLIGHT]) + each("walking_steadiness", [IOS_STEADINESS])
                  + each("sleeping_wrist_temperature", [IOS_WRIST])
                  + each("breathing_disturbances", [IOS_BREATHING]))

RESERIALISED = json.dumps(json.loads(SYNC_1842), ensure_ascii=False, indent=2, sort_keys=True)
HEX_DECODED_SIGNATURE = "sha256=" + hmac.new(bytes.fromhex(HEX_SECRET), ANDROID_PING.encode("utf-8"),
                                             hashlib.sha256).hexdigest()

CASES = [
    {
        "name": "android-sync",
        "level": "must",
        "about": "A Health Connect sync from the Android app: daily_totals, steps, a night with stages, two heart "
                 "rate samples of one record, a run, and _diagnostics. The exercise title holds UTF-8 outside ASCII.",
        "secret": SECRET,
        "requests": [ok(SYNC_1842)],
        "state": state(SYNC_1842_RECORDS, each("daily_totals", [DT_18, DT_19, DT_20_A])),
    },
    {
        "name": "ios-sync",
        "level": "must",
        "about": "A sync from the iOS app: sorted keys, / written as \\/, whole doubles without a decimal point. "
                 "It carries keys only an iPhone sends (activity_rings, time_in_daylight, walking_steadiness, "
                 "sleeping_wrist_temperature, breathing_disturbances), an exercise type as a name, and a night "
                 "with an in_bed stage. A day of activity_rings has no uuid and is kept by its date.",
        "secret": SECRET,
        "requests": [ok(IOS_SYNC_42)],
        "state": state(IOS_42_RECORDS + each("sleep", [IOS_SLEEP]),
                       each("daily_totals", [IOS_DT_18, IOS_DT_19, IOS_DT_20])
                       + each("activity_rings", [IOS_RINGS_19, IOS_RINGS_20])),
    },
    {
        "name": "android-screen-time",
        "level": "must",
        "about": "A Screen Time payload from the Android app with the use per quarter of an hour. A real one "
                 "holds the last 7 days; this one holds 2. Days are kept by date.",
        "secret": SECRET,
        "requests": [ok(SCREEN_TIME)],
        "state": state(days=each("screen_time", [SCREEN_DAY_20, SCREEN_DAY_19])),
    },
    {
        "name": "android-test-ping",
        "level": "must",
        "about": "The Android test ping, sent by Send test and right after pairing. It carries no data: answer "
                 "2xx and store nothing. writeback.answer is for the Home Assistant integration; ignore it.",
        "secret": SECRET,
        "requests": [ok(ANDROID_PING)],
        "state": state(),
    },
    {
        "name": "ios-body-measurements",
        "level": "must",
        "since": "1.1.0",
        "about": "Specification 1.1: an iOS sync with body_mass_index and waist_circumference, which the iPhone "
                 "app sends from 1.16.0, next to a steps record. A 1.1 receiver keeps them as records; a 1.0 "
                 "receiver still answers 2xx and keeps the steps (R4).",
        "secret": SECRET,
        "requests": [ok(IOS_SYNC_BODY)],
        "state": state(each("steps", [IOS_STEPS]) + each("body_mass_index", [IOS_BMI])
                       + each("waist_circumference", [IOS_WAIST]), []),
    },
    {
        "name": "ios-test-ping",
        "level": "must",
        "about": "The iOS test ping: the same fields, sorted, with source healthkit_ios.",
        "secret": SECRET,
        "requests": [ok(IOS_PING)],
        "state": state(),
    },
    {
        "name": "same-record-twice",
        "level": "must",
        "about": "Sync 1842 arrives twice with the same bytes (the app timed out waiting and sent it again), then "
                 "sync 1843 sends the whole heart rate record again with one new sample. Keyed on uuid, the "
                 "receiver holds each sample once. Today's daily_totals come from 1843, the higher sequence.",
        "secret": SECRET,
        "requests": [ok(SYNC_1842), ok(SYNC_1842), ok(SYNC_1843)],
        "state": state(SYNC_1842_RECORDS + each("heart_rate", [HR_3]),
                       each("daily_totals", [DT_18, DT_19, DT_20_B])),
    },
    {
        "name": "late-payload",
        "level": "should",
        "about": "Sync 1843 arrives before 1842, which waited in the outbox. 1842 still holds records no later "
                 "payload repeats, so its records are applied, but today's daily_totals stay those of 1843.",
        "secret": SECRET,
        "requests": [ok(SYNC_1843), ok(SYNC_1842)],
        "state": state(SYNC_1842_RECORDS + each("heart_rate", [HR_3]),
                       each("daily_totals", [DT_18, DT_19, DT_20_B])),
    },
    {
        "name": "deletion",
        "level": "must",
        "about": "A meal is edited in Cronometer, which deletes it and writes a new one: sync 2102 names the old "
                 "uuid in deleted_records and carries the new record. Then a deletion payload, 2103, names a heart "
                 "rate record: every sample whose uuid is that id followed by # goes.",
        "secret": SECRET,
        "requests": [ok(SYNC_2101), ok(SYNC_2102), ok(DELETION_2103)],
        "state": state(each("nutrition", [MEAL_EDITED]), each("daily_totals", [DT_18, DT_19, DT_20_D])),
    },
    {
        "name": "late-payload-after-deletion",
        "level": "should",
        "about": "Sync 2101 arrives again after 2102 deleted its meal. A record from a payload with a lower "
                 "sequence than the one that deleted it stays deleted; its heart rate samples are applied.",
        "secret": SECRET,
        "requests": [ok(SYNC_2101), ok(SYNC_2102), ok(SYNC_2101)],
        "state": state(each("heart_rate", [HR_D1, HR_D2]) + each("nutrition", [MEAL_EDITED]),
                       each("daily_totals", [DT_18, DT_19, DT_20_D])),
    },
    {
        "name": "deletion-arrives-late",
        "level": "should",
        "about": "Fitbit revises a night: 3001 sends it, 3002 deletes it, 3003 writes it again under the same "
                 "uuid. 3002 arrives last. A deletion from a payload with a lower sequence than the one the "
                 "stored record came from leaves the record in place.",
        "secret": SECRET,
        "requests": [ok(NIGHT_3001), ok(NIGHT_3003), ok(NIGHT_DELETED_3002)],
        "state": state(each("sleep", [NIGHT_REVISED]), each("daily_totals", [DT_19, DT_20_D, DT_21])),
    },
    {
        "name": "late-sample-after-record-deletion",
        "level": "should",
        "about": "2103 deletes a heart rate record, then 2101, which carried two of its samples, arrives again. "
                 "The samples, <record id>#<ms>, stay deleted: the deletion of the record covers them.",
        "secret": SECRET,
        "requests": [ok(SYNC_2101), ok(DELETION_2103), ok(SYNC_2101)],
        "state": state(each("nutrition", [MEAL]), each("daily_totals", [DT_18, DT_19, DT_20_C])),
    },
    {
        "name": "deleted-then-written-again",
        "level": "must",
        "about": "Fitbit revises a night by deleting it and writing it again under the same uuid. A deleted uuid "
                 "is not retired: when it arrives again in a later payload, store it again.",
        "secret": SECRET,
        "requests": [ok(NIGHT_3001), ok(NIGHT_DELETED_3002), ok(NIGHT_3003)],
        "state": state(each("sleep", [NIGHT_REVISED]), each("daily_totals", [DT_19, DT_20_D, DT_21])),
    },
    {
        "name": "written-again-after-the-clock-was-set-back",
        "level": "must",
        "since": "1.2.0",
        "about": "The same three payloads, with the clock of the phone set back an hour after the deletion: "
                 "3001 sends the night, 3002 deletes it at 06:15, and 3003, which writes it again, says 05:30. "
                 "Within one install sequence decides, also for a tombstone: 3003 is the later payload, and "
                 "the night is stored again. The timestamp of a tombstone decides only where the sequences "
                 "cannot be compared, across installs or without one (R25).",
        "secret": SECRET,
        "requests": [ok(NIGHT_3001), ok(NIGHT_DELETED_3002), ok(NIGHT_3003_CLOCK_BACK)],
        "state": state(each("sleep", [NIGHT_REVISED]), each("daily_totals", [DT_19, DT_20_D, DT_21])),
    },
    {
        "name": "ios-night-grows",
        "level": "must",
        "about": "An iOS night is sent, then sent again with a stage added at its end. The session keeps its "
                 "uuid, which comes from its earliest stage: replace the stored session.",
        "secret": SECRET,
        "requests": [ok(IOS_SYNC_42), ok(IOS_SYNC_43)],
        "state": state(IOS_42_RECORDS + each("sleep", [IOS_SLEEP_LONGER]),
                       each("daily_totals", [IOS_DT_18, IOS_DT_19, IOS_DT_20_LATER])
                       + each("activity_rings", [IOS_RINGS_19, IOS_RINGS_20])),
    },
    {
        "name": "ios-sleep-stage-deleted",
        "level": "should",
        "about": "After sync 42, a deletions-only payload names a heart rate sample and the awake stage of the "
                 "night. On iOS a sleep deletion names a stage, and the night is not sent again for it: take the "
                 "stage out of the stored session and keep its other fields. Then 42 arrives again, late: the "
                 "stage and the sample stay deleted.",
        "secret": SECRET,
        "requests": [ok(IOS_SYNC_42), ok(IOS_DELETE_AWAKE), ok(IOS_SYNC_42)],
        "state": state([r for r in IOS_42_RECORDS if r[0] != "heart_rate"] + each("sleep", [IOS_SLEEP_WITHOUT_AWAKE]),
                       each("daily_totals", [IOS_DT_18, IOS_DT_19, IOS_DT_20])
                       + each("activity_rings", [IOS_RINGS_19, IOS_RINGS_20])),
    },
    {
        "name": "ios-night-new-uuid",
        "level": "should",
        "about": "The earliest stage of an iOS night, the iPhone's in_bed, is deleted. When a stage is added "
                 "later, sync 45 sends the night again, built from what is left, under a new uuid. The stored "
                 "session from the same source overlaps it in time: replace it, so the night is held once.",
        "secret": SECRET,
        "requests": [ok(IOS_SYNC_42), ok(IOS_DELETE_IN_BED), ok(IOS_SYNC_45)],
        "state": state(IOS_42_RECORDS + each("sleep", [IOS_SLEEP_NEW_UUID]),
                       each("daily_totals", [IOS_DT_18, IOS_DT_19, IOS_DT_20_LATER])
                       + each("activity_rings", [IOS_RINGS_19, IOS_RINGS_20])),
    },
    {
        "name": "ios-night-split",
        "level": "should",
        "about": "The iOS app splits a night in two overlapping sessions when an hour passes between two stages "
                 "while in_bed goes on. Both come in one payload, which arrives twice. Replacing an overlapping "
                 "session applies against sessions of earlier payloads, never between the sessions of one "
                 "payload: both are kept.",
        "secret": SECRET,
        "requests": [ok(IOS_SYNC_49), ok(IOS_SYNC_49)],
        "state": state(each("sleep", [IOS_SPLIT_FIRST, IOS_SPLIT_SECOND])),
    },
    {
        "name": "ios-period-new-uuid",
        "level": "should",
        "about": "An iOS period of two flow days, then a day before them is logged: sync 48 sends the period "
                 "again with a new first day and so a new uuid. The stored period from the same source "
                 "overlaps it: replace it.",
        "secret": SECRET,
        "requests": [ok(IOS_SYNC_47), ok(IOS_SYNC_48)],
        "state": state(each("menstruation_flow", IOS_FLOWS + [IOS_FLOW_EARLIER])
                       + each("menstruation_period", [IOS_PERIOD_LONGER])),
    },
    {
        "name": "ios-total-left-out",
        "level": "should",
        "about": "Sync 46 leaves distance_meters out of every day because that query timed out. A field that "
                 "is missing means unknown, not 0: merge daily_totals per field and keep the stored distance.",
        "secret": SECRET,
        "requests": [ok(IOS_SYNC_42), ok(IOS_SYNC_46)],
        "state": state(IOS_42_RECORDS + each("sleep", [IOS_SLEEP]),
                       each("daily_totals", [IOS_DT_18, IOS_DT_19,
                                             {**IOS_DT_20, **IOS_TOTALS_NO_DISTANCE[2]}])
                       + each("activity_rings", [IOS_RINGS_19, IOS_RINGS_20])),
    },
    {
        "name": "backfill",
        "level": "must",
        "about": "After sync 1842, a backfill: an empty window (one payload, window_complete true, no records), "
                 "then a window in two payloads, the first with window_complete false. It sends records the "
                 "receiver already holds, which keyed on uuid changes nothing, and one older record. Every "
                 "record of 1842 lies in the second window and comes again in it, so a receiver that drops what "
                 "a complete window did not send (a MAY) holds the same.",
        "secret": SECRET,
        "requests": [ok(SYNC_1842), ok(BACKFILL_EMPTY), ok(BACKFILL_PART_1), ok(BACKFILL_PART_2)],
        "state": state(SYNC_1842_RECORDS + each("steps", [STEPS_OLD]) + each("heart_rate", [HR_3]),
                       each("daily_totals", BACKFILL_TOTALS)),
    },
    {
        "name": "reinstall",
        "level": "should",
        "needs_clock": True,
        "about": "After sync 1842 the app is reinstalled and its sequence starts again at 1. Payload 1 has a "
                 "lower sequence than 1842 but a later timestamp: a new install, not a late payload, so its day "
                 "applies. sequence orders payloads within one install only. Then 2, then 1 again, late: within "
                 "the new install 2 is newer, and today's figure stays that of 2.",
        "secret": SECRET,
        "requests": [ok(SYNC_1842), ok(REINSTALL_1), ok(REINSTALL_2), ok(REINSTALL_1)],
        "state": state(SYNC_1842_RECORDS + each("steps", [STEPS_LATER, STEPS_LATEST]),
                       each("daily_totals", [DT_18, DT_19, DT_20_F])),
    },
    {
        "name": "replay-after-reinstall",
        "level": "should",
        "since": "1.2.0",
        "about": "3001 sends a night and 3002 deletes it. Three days later the app is installed again and its "
                 "sequence starts at 1, so the sequence of the deletion no longer says anything. Then 3001 "
                 "arrives again, replayed or late. A deletion keeps the timestamp of the payload that made it, "
                 "and 3001 was built before it: the night stays deleted.",
        "secret": SECRET,
        "requests": [ok(NIGHT_3001), ok(NIGHT_DELETED_3002), ok(NEW_INSTALL), ok(NIGHT_3001)],
        "state": state(each("steps", [STEPS_24]), each("daily_totals", [DT_19, DT_20_D, DT_21, DT_22, DT_23, DT_24])),
    },
    {
        "name": "replay-after-new-install-deleted",
        "level": "should",
        "since": "1.2.0",
        "needs_clock": True,
        "about": "3001 sends a night. The app is installed again: payload 1 reads the night again and payload 2 "
                 "deletes it. Then 3001 arrives again. Its sequence is higher than that of the deletion, but it "
                 "comes from the old install, and it was built before the deletion: the night stays deleted.",
        "secret": SECRET,
        "requests": [ok(NIGHT_3001), ok(NEW_INSTALL_NIGHT_HELD), ok(NEW_INSTALL_DELETES), ok(NIGHT_3001)],
        "state": state(each("steps", [STEPS_24]), each("daily_totals", [DT_19, DT_20_D, DT_21, DT_22, DT_23, DT_24])),
    },
    {
        "name": "written-again-after-reinstall",
        "level": "should",
        "since": "1.2.0",
        "needs_clock": True,
        "about": "3001 sends a night and 3002 deletes it. Fitbit writes it again under the same uuid, and the "
                 "first payload of a new install carries it. That payload was built after the deletion, so the "
                 "night is stored again: a deletion does not retire a uuid across installs either.",
        "secret": SECRET,
        "requests": [ok(NIGHT_3001), ok(NIGHT_DELETED_3002), ok(NEW_INSTALL_NIGHT_AGAIN)],
        "state": state(each("steps", [STEPS_24]) + each("sleep", [NIGHT_REVISED]),
                       each("daily_totals", [DT_19, DT_20_D, DT_21, DT_22, DT_23, DT_24])),
    },
    {
        "name": "old-day-after-reinstall",
        "level": "should",
        "since": "1.3.0",
        "needs_clock": True,
        "about": "Payload 49 of an install says 800 steps for today. The app is installed again and payload 1 of "
                 "the new install, built at 18:00, says 5000. Then payload 50 of the old install arrives, built "
                 "at 09:15 with 1000 steps. Its sequence is the highest of the three, but it was built before the "
                 "new install began, so it comes from the earlier install and its sequence is compared with "
                 "nothing. The stored day came from a payload with a later timestamp and stays at 5000. The steps "
                 "record that only payload 50 carries is new to the receiver and is stored.",
        "secret": SECRET,
        "requests": [ok(OLD_49), ok(NEW_1), ok(OLD_50)],
        "state": NEW_INSTALL_DECIDES,
    },
    {
        "name": "old-record-after-reinstall",
        "level": "should",
        "since": "1.3.0",
        "needs_clock": True,
        "about": "The same three payloads around one record. A meal is edited in place, under the same uuid: "
                 "payload 49 has it as it was, payload 50 of the old install an edit of 09:10, and payload 1 of "
                 "the new install an edit made after the reinstall. Payload 50 arrives last. The stored copy came "
                 "from a payload with a later timestamp: the edit made after the reinstall stays.",
        "secret": SECRET,
        "requests": [ok(OLD_49_MEAL), ok(NEW_1_MEAL), ok(OLD_50_MEAL)],
        "state": state(each("nutrition", [MEAL_26_NEW]), each("daily_totals", [DT_25])),
    },
    {
        "name": "old-deletion-after-reinstall",
        "level": "should",
        "since": "1.3.0",
        "needs_clock": True,
        "about": "Payload 50 of the old install deletes the meal, and arrives after payload 1 of the new install "
                 "stored a newer copy of it. A deletion from a payload of an earlier install does not remove a "
                 "stored record that came from a payload with a later timestamp: the meal stays.",
        "secret": SECRET,
        "requests": [ok(OLD_49_MEAL), ok(NEW_1_MEAL), ok(OLD_50_DELETES_MEAL)],
        "state": state(each("nutrition", [MEAL_26_NEW]), each("daily_totals", [DT_25])),
    },
    *[{
        "name": name,
        "level": "should",
        "since": "1.3.0",
        **({"needs_clock": True} if accepted else {}),
        "about": f"The three payloads of old-day-after-reinstall, with the timestamp of the new install's payload "
                 f"written as {text}: {why}. "
                 + ("It is a time, and names an instant after payload 49 was built: the payload shows a new "
                    "install, and its day stays." if accepted else
                    "It is not a time, so the payload has none: it is not taken for a new install, its sequence 1 "
                    "is lower than 49 and its day does not apply, and payload 50 then decides the day. The "
                    "payload is not refused for it, and its record is stored."),
        "secret": SECRET,
        "requests": [ok(OLD_49), at(TIME_FORM_ARRIVES, ok(new_install_1(text)) if accepted and text.endswith("Z")
                                    else {**ok(new_install_1(text)), "valid": False}), ok(OLD_50)],
        "state": NEW_INSTALL_DECIDES if accepted else PAYLOAD_50_DECIDES,
    } for name, text, accepted, why in TIME_FORMS],
    {
        "name": "time-compared-to-the-last-digit",
        "level": "should",
        "since": "1.3.0",
        "needs_clock": True,
        "about": "The new install's payload is built at 18:00:07.530118306 and payload 50 of the old install at "
                 "18:00:07.530118305, one nanosecond earlier. Times are compared as instants, to the last digit "
                 "of the fraction: payload 50 is of the earlier install and the day stays at 5000. A receiver "
                 "that keeps a time as a floating-point number of seconds calls the two equal.",
        "secret": SECRET,
        "requests": [ok(OLD_49), ok(NEW_1_NANOSECOND), ok(OLD_50_NANOSECOND_BEFORE)],
        "state": NEW_INSTALL_DECIDES,
    },
    {
        "name": "old-payload-at-the-start-of-the-new-install",
        "level": "should",
        "since": "1.4.0",
        "needs_clock": True,
        "about": "The three payloads of old-day-after-reinstall, with payload 50 of the old install built at the "
                 "very instant the new install began, 18:00:07.530: the iOS app writes whole seconds, so two "
                 "payloads can say the same one. A payload with a sequence whose effective time is not later than "
                 "the start of the current install comes from an earlier install, also at the same instant. At "
                 "equal effective times the version the later install stored stays: the day stays at 5000, and the "
                 "steps record that only payload 50 carries is stored.",
        "secret": SECRET,
        "requests": [ok(OLD_49), ok(NEW_1), ok(old_install_50(NEW_1_TIME))],
        "state": NEW_INSTALL_DECIDES,
    },
    {
        "name": "old-deletion-at-the-start-of-the-new-install",
        "level": "should",
        "since": "1.4.0",
        "needs_clock": True,
        "about": "The same instant for a deletion: payload 50 of the old install deletes the meal and says "
                 "18:00:07.530, the instant of the payload the new install began with, which stored a newer "
                 "copy of that meal. The copy of the later install stays.",
        "secret": SECRET,
        "requests": [ok(OLD_49_MEAL), ok(NEW_1_MEAL),
                     ok(android_health(NEW_1_TIME, 50, deleted=[{"type": "nutrition", "uuid": MEAL_26["uuid"]}]))],
        "state": state(each("nutrition", [MEAL_26_NEW]), each("daily_totals", [DT_25])),
    },
    {
        "name": "two-installs-alternate",
        "level": "should",
        "since": "1.4.0",
        "needs_clock": True,
        "about": "Two phones send to one address, which a receiver that uses sequence must not allow (R32): "
                 "the old install, at payload 49, and another phone that starts at 1. Each payload of the one "
                 "looks like a new install after the other, and a receiver that only follows the sequence "
                 "numbers lets the day flip on every sync, between the steps of two people. Payloads 49, 1, 50 "
                 "and 2 arrive as they were built, and the day follows the latest. Then payload 51 of the old "
                 "install arrives, built at 09:20, five minutes before payload 2: it is of an earlier install, "
                 "its effective time decides, and the day of 09:25 stays. Its steps record is stored. A receiver "
                 "says that two installs share the address, in its log or where its user sees it (R43); the "
                 "state does not show that.",
        "secret": SECRET,
        "requests": [ok(OLD_49), ok(OTHER_PHONE_1), ok(OLD_50), ok(OTHER_PHONE_2), ok(OLD_51)],
        "state": state(each("steps", [STEPS_26_A, STEPS_26_OTHER_A, STEPS_26_B, STEPS_26_OTHER_B, STEPS_26_D]),
                       each("daily_totals", [DT_25, DT_26_OTHER_5200])),
    },
    {
        "name": "timestamp-in-2099",
        "level": "should",
        "since": "1.4.0",
        "needs_clock": True,
        "about": "The clock of the phone says 2099 while payload 6 is built, and is right again afterwards. "
                 "Payload 7 arrives first, with 100 steps for today. Then payload 6 arrives, late, when the "
                 "receiver's clock says 08:10 on 27 November 2026: its timestamp lies after that, so its "
                 "effective time is 08:10, the moment it arrived. It cannot be told from a new install (a "
                 "lower sequence, a later time), so its 50 steps apply and the install starts at 08:10. Payloads "
                 "8 and 9, built at 08:15 and 08:30, are later than that start: their 300 and 400 steps apply. A "
                 "receiver that orders by the timestamp as written keeps 2099 as the start of the install, takes "
                 "every later payload for one of an earlier install, and holds 50 steps until 2099.",
        "secret": SECRET,
        "requests": [ok(AHEAD_7), at("2026-11-27T08:10:00Z", ok(AHEAD_6_IN_2099)), ok(AHEAD_8), ok(AHEAD_9)],
        "state": state(each("steps", [STEPS_27_A, STEPS_27_B, STEPS_27_C, STEPS_27_D]), each("daily_totals", [day_27(400)])),
    },
    {
        "name": "reinstall-with-the-clock-in-2099",
        "level": "should",
        "since": "1.4.0",
        "needs_clock": True,
        "about": "Payload 31 of an install carries a meal. The app is installed again while the clock of the "
                 "phone says 2099: payload 1 reads the day again, the meal with it, and arrives when the "
                 "receiver's clock says 09:30. Its effective time is that moment, and so is the start of the new "
                 "install. Then the clock is set right, and payload 2, built at 09:45, deletes the meal and "
                 "carries a new total. It is later than the start of the install by its effective time, and "
                 "newer than payload 1 by its sequence: the meal goes and the day says 950 steps. A receiver "
                 "that orders by the timestamp as written takes payload 2 for one of an earlier install, and "
                 "keeps the meal and 900 steps.",
        "secret": SECRET,
        "requests": [ok(WRONG_OLD_31), at("2026-11-27T09:30:06Z", ok(WRONG_NEW_1_IN_2099)), ok(WRONG_NEW_2)],
        "state": state(each("steps", [STEPS_27_E, STEPS_27_F, STEPS_27_G]), each("daily_totals", [day_27(950)])),
    },
    {
        "name": "clock-set-back-then-a-late-payload",
        "level": "should",
        "since": "1.4.0",
        "about": "Payload 11 is built at 12:00 with 50 steps and waits in the outbox. The clock of the phone is "
                 "set back an hour. Payload 12 says 11:05 and 200 steps, and arrives when the receiver's clock "
                 "says 12:05. Then payload 11 arrives: a lower sequence, and a timestamp later than that of "
                 "payload 12. It is still a late payload of the same install: it was built before payload 12 "
                 "arrived, which the receiver knows by its own clock, whatever the phone's said. Its day does "
                 "not apply and its record does. Payload 13 says 11:20 and 300 steps, and applies: within one "
                 "install sequence decides, and a clock that was set back blocks nothing. A receiver that "
                 "compares the two timestamps takes payload 11 for a new install, drops the day to 50 steps, "
                 "and refuses every payload the phone builds until its clock passes 12:00 again.",
        "secret": SECRET,
        "requests": [at("2026-11-27T12:05:01Z", ok(BACK_12)), at("2026-11-27T12:07:00Z", ok(BACK_11)),
                     at("2026-11-27T12:20:02Z", ok(BACK_13))],
        "state": state(each("steps", [STEPS_27_I, STEPS_27_H, STEPS_27_J]), each("daily_totals", [day_27(300)])),
    },
    {
        "name": "old-buckets-after-reinstall",
        "level": "should",
        "since": "1.4.0",
        "needs_clock": True,
        "about": "Buckets across a reinstall. Payload 49 of an install sends the steps hour from 08:00 with 15 "
                 "steps and a minute of heart rate. The app is installed again, and payload 1 of the new install, "
                 "built at 18:00, sends that hour whole with 500 steps, and the minute from 08:59 with its four "
                 "samples. Then payload 50 of the old install arrives, built at 09:15: the hour with complete "
                 "and 20 steps, the minute from 08:59 with two samples and no complete, and a minute the "
                 "receiver does not hold. It is of the earlier install, and the two windows it would change "
                 "came from a payload with a later effective time: the hour stays at 500 and the minute is not "
                 "added to. The minute from 09:10 is new and is stored.",
        "secret": SECRET,
        "requests": [ok(OLD_49_BUCKETS), ok(NEW_1_BUCKETS), ok(OLD_50_BUCKETS)],
        "state": state(days=each("daily_totals", [DT_25, DT_26_NEW]),
                       buckets=each("heart_rate", [HR_26_0858, HR_26_0859_NEW, HR_26_0910])
                       + each("steps", [STEPS_26_08_NEW])),
    },
    {
        "name": "android-heartbeat",
        "level": "must",
        "about": "After sync 1842, a heartbeat: what an Android phone with Receive switched on posts when a sync "
                 "has nothing to send. It carries a writeback block and nothing to act on, and no sequence. "
                 "Answer 2xx; what is stored stays as it was.",
        "secret": SECRET,
        "requests": [ok(SYNC_1842), ok(HEARTBEAT)],
        "state": state(SYNC_1842_RECORDS, each("daily_totals", [DT_18, DT_19, DT_20_A])),
    },
    {
        "name": "deletion-with-writeback",
        "level": "must",
        "since": "1.2.0",
        "about": "The deletion payload 2103 as the Receive address gets it, with a writeback block. A writeback "
                 "block does not make a payload a heartbeat: a heartbeat has nothing to act on, and this "
                 "payload has deleted_records. Apply them: the heart rate samples go.",
        "secret": SECRET,
        "requests": [ok(SYNC_2101), ok(DELETION_2103_RECEIVE)],
        "state": state(each("nutrition", [MEAL]), each("daily_totals", [DT_18, DT_19, DT_20_C])),
    },
    {
        "name": "buckets-same-payload-twice",
        "level": "must",
        "about": "A sync with heart rate as one value per minute and steps as one per hour, which arrives twice "
                 "with the same bytes. A receiver that stores buckets holds each window once: the heart rate "
                 "buckets carry no complete, so applying the payload again would count their samples twice. "
                 "Buckets have no uuid and are kept by type and bucket_start.",
        "secret": SECRET,
        "requests": [ok(BUCKETS_1846), ok(BUCKETS_1846)],
        "state": state(days=each("daily_totals", [DT_18, DT_19, DT_20_E]),
                       buckets=each("heart_rate", [HR_0858, HR_0859]) + each("steps", [STEPS_07, STEPS_08])),
    },
    {
        "name": "buckets-combined-and-replaced",
        "level": "must",
        "about": "After sync 1846 a watch uploads late, and 1847 sends three windows again. The heart rate "
                 "minute and the first steps hour come without complete: add them to the stored window "
                 "(sample_count and total added, the smaller min, the larger max, avg weighted by "
                 "sample_count, sources joined; the result is not complete). The second steps hour comes "
                 "with complete: replace the stored window. Then 1846 arrives again and changes nothing.",
        "secret": SECRET,
        "requests": [ok(BUCKETS_1846), ok(BUCKETS_1847), ok(BUCKETS_1846)],
        "state": state(days=each("daily_totals", [DT_18, DT_19, DT_20_F]),
                       buckets=each("heart_rate", [HR_0858, HR_0859_BOTH])
                       + each("steps", [STEPS_07_BOTH, STEPS_08_WHOLE])),
    },
    {
        "name": "late-whole-bucket",
        "level": "should",
        "since": "1.4.0",
        "about": "Sync 1861 sends the steps hour from 08:00 whole, with 500 steps, and two samples for a minute "
                 "of heart rate. Then sync 1860 arrives, which waited in the outbox: the same hour with "
                 "complete and 20 steps, as it stood a quarter of an hour earlier, and three samples for that "
                 "minute. A whole window is a version, like a record or a day: it does not replace one that "
                 "came from a payload with a higher sequence, and the hour stays at 500. A window without "
                 "complete is a part that no other payload repeats: it is added, also from a late payload.",
        "secret": SECRET,
        "requests": [ok(BUCKETS_1861), ok(BUCKETS_1860)],
        "state": state(days=each("daily_totals", [DT_18, DT_19, DT_20_F]),
                       buckets=each("heart_rate", [HR_0910_BOTH]) + each("steps", [STEPS_08_AT_1861])),
    },
    {
        "name": "exercise-figures-left-out",
        "level": "should",
        "about": "After sync 1842, the run is renamed and 1845 sends it again under the same uuid, without kcal "
                 "and meters: the app ran out of time to ask for them. A field that is missing from a newer "
                 "copy means unknown, not removed: store the new copy and keep the stored kcal and meters.",
        "secret": SECRET,
        "requests": [ok(SYNC_1842), ok(SYNC_1845)],
        "state": state(each("steps", [STEPS]) + each("sleep", [SLEEP]) + each("heart_rate", [HR_1, HR_2])
                       + each("exercise", [{**EXERCISE_RENAMED, "kcal": EXERCISE["kcal"], "meters": EXERCISE["meters"]}]),
                       each("daily_totals", [DT_18, DT_19, DT_20_C])),
    },
    {
        "name": "screen-time-day-without-slots",
        "level": "should",
        "about": "Two Screen Time payloads of four days. In the second, the day before yesterday comes "
                 "without slots, because they were delivered before: a day without the slots key keeps the "
                 "stored slots and their slot_minutes, and takes the rest from the arriving day. Today comes "
                 "with more slots, which replace the stored ones as a whole. The oldest day comes with "
                 "\"slots\": [], which is not a missing key: it had no use, and the stored slots go.",
        "secret": SECRET,
        "requests": [ok(SCREEN_TIME_1848), ok(SCREEN_TIME_1849)],
        "state": state(days=each("screen_time", [SCREEN_DAY_20_LATER, SCREEN_DAY_19, SCREEN_DAY_18,
                                                 SCREEN_DAY_17_UNUSED])),
    },
    {
        "name": "payload-without-sequence",
        "level": "must",
        "about": "After sync 1843, a payload of an app version from before sequence existed. A missing sequence "
                 "means unknown, not 0: the payload is not older than what is stored, and it is not dropped. "
                 "Its record is stored and its days replace the stored ones.",
        "secret": SECRET,
        "requests": [ok(SYNC_1843), ok(NO_SEQUENCE)],
        "state": state(each("heart_rate", [HR_1, HR_2, HR_3]) + each("steps", [STEPS_BEFORE_SEQUENCE]),
                       each("daily_totals", [DT_18, DT_19, DT_20_A])),
    },
    *[{
        "name": name,
        "level": "must",
        "since": "1.3.0",
        "about": f"After sync 1843, a payload built at 07:40 with \"sequence\": {json.dumps(value)}, {what}. sequence "
                 "is a whole number from 0 to 2^53 - 1, and anything else is read as no sequence: the payload "
                 "applies, and is not counted as the highest sequence or taken for a new install. Then sync "
                 "1844 arrives, built at 07:35. Its day replaces the stored one, which has no sequence. A "
                 "receiver that read the value as a number keeps the day of 07:40 instead.",
        "secret": SECRET,
        "requests": [ok(SYNC_1843), {**ok(odd_sequence(value)), "valid": False}, ok(SYNC_1844)],
        "state": state(each("heart_rate", [HR_1, HR_2, HR_3]) + each("steps", [STEPS_ODD, STEPS_1844]),
                       each("daily_totals", [DT_18, DT_19, DT_20_AT_1844])),
    } for name, value, what in ODD_SEQUENCES],
    {
        "name": "sequence-with-a-decimal-point",
        "level": "should",
        "since": "1.3.0",
        "about": "The same three payloads with \"sequence\": 1845.0 on the one built at 07:40. A number counts "
                 "by its value, so this is sequence 1845: sync 1844 is the older one and its day does not "
                 "apply. A sender writes digits only.",
        "secret": SECRET,
        "requests": [ok(SYNC_1843), {**ok(odd_sequence(1845.0)), "valid": False}, ok(SYNC_1844)],
        "state": state(each("heart_rate", [HR_1, HR_2, HR_3]) + each("steps", [STEPS_ODD, STEPS_1844]),
                       each("daily_totals", [DT_18, DT_19, DT_20_ODD])),
    },
    {
        "name": "another-sender",
        "level": "must",
        "since": "1.2.0",
        "about": "A payload from a sender that is not a Life Dashboard app: source is its own identifier, "
                 "com.example.healthapp, and the JSON is written with spaces. A source a receiver does not "
                 "know is not a reason to refuse: every source but screen_time is a health payload, stored "
                 "like any other. Its heart rate variability says its method, as such a sender must.",
        "secret": SECRET,
        "requests": [ok(OTHER_SYNC)],
        "state": state(each("steps", [OTHER_STEPS]) + each("heart_rate_variability", [OTHER_HRV]),
                       each("daily_totals", [OTHER_DAY])),
        "hrv": {OTHER_HRV["uuid"]: "sdnn"},
    },
    {
        "name": "another-sender-hrv-without-method",
        "level": "must",
        "since": "1.2.0",
        "about": "The same payload without method on its heart rate variability, which a sender with a source "
                 "of its own may not leave out. The record is stored as it arrived, and nothing says whether "
                 "it is RMSSD or SDNN: keep it out of both series.",
        "secret": SECRET,
        "requests": [{**ok(OTHER_SYNC_NO_METHOD), "valid": False}],
        "state": state(each("steps", [OTHER_STEPS]) + each("heart_rate_variability", [OTHER_HRV_PLAIN]),
                       each("daily_totals", [OTHER_DAY])),
        "hrv": {OTHER_HRV["uuid"]: "unknown"},
    },
    {
        "name": "another-sender-exercise",
        "level": "must",
        "since": "1.3.0",
        "about": "A run from that sender. The type of its exercise is a canonical name, running, as a sender "
                 "with a source of its own must write it. A receiver stores it like any other record.",
        "secret": SECRET,
        "requests": [ok(OTHER_SYNC_RUN)],
        "state": state(each("exercise", [OTHER_RUN]), each("daily_totals", [OTHER_DAY])),
    },
    {
        "name": "another-sender-hrv-buckets",
        "level": "must",
        "since": "1.3.0",
        "about": "Heart rate variability from that sender as one value per quarter of an hour. From "
                 "specification 1.3 a bucket says its method like a record does: sdnn here. The window is "
                 "stored as it arrived; hrv says how it is read, by its bucket_start.",
        "secret": SECRET,
        "requests": [ok(OTHER_SYNC_HRV_BUCKETS)],
        "state": state(buckets=each("heart_rate_variability", [OTHER_HRV_BUCKET])),
        "hrv": {OTHER_HRV_BUCKET["bucket_start"]: "sdnn"},
    },
    {
        "name": "another-sender-hrv-buckets-without-method",
        "level": "must",
        "since": "1.3.0",
        "about": "The same window without method, which a sender with a source of its own may not leave out. "
                 "It is stored as it arrived, and nothing says whether it is RMSSD or SDNN: keep it out of "
                 "both series.",
        "secret": SECRET,
        "requests": [{**ok(OTHER_SYNC_HRV_BUCKETS_NO_METHOD), "valid": False}],
        "state": state(buckets=each("heart_rate_variability", [OTHER_HRV_BUCKET_PLAIN])),
        "hrv": {OTHER_HRV_BUCKET["bucket_start"]: "unknown"},
    },
    {
        "name": "android-hrv-buckets",
        "level": "must",
        "since": "1.3.0",
        "about": "Heart rate variability from Android as one value per quarter of an hour, without method, as "
                 "the app sends it. A bucket without method is read by the payload's source, like a record: "
                 "health_connect means rmssd.",
        "secret": SECRET,
        "requests": [ok(SYNC_HRV_BUCKETS)],
        "state": state(days=each("daily_totals", [DT_18, DT_19, DT_20_A]),
                       buckets=each("heart_rate_variability", [HRV_BUCKET])),
        "hrv": {HRV_BUCKET["bucket_start"]: "rmssd"},
    },
    {
        "name": "android-hrv-method",
        "level": "must",
        "since": "1.2.0",
        "about": "Heart rate variability from Android, one record without method and one that says rmssd. "
                 "Android's figure is RMSSD and the iPhone's SDNN, two measures that do not belong in one "
                 "series. A record without method is read by the payload's source: health_connect means "
                 "rmssd. Both records are stored as they arrived; hrv says how each is read.",
        "secret": SECRET,
        "requests": [ok(SYNC_HRV)],
        "state": state(each("heart_rate_variability", [HRV, HRV_NAMED]),
                       each("daily_totals", [DT_18, DT_19, DT_20_A])),
        "hrv": {HRV["uuid"]: "rmssd", HRV_NAMED["uuid"]: "rmssd"},
    },
    {
        "name": "ios-hrv-method",
        "level": "must",
        "since": "1.2.0",
        "about": "Heart rate variability from the iPhone without method: healthkit_ios means sdnn.",
        "secret": SECRET,
        "requests": [ok(IOS_SYNC_HRV)],
        "state": state(each("heart_rate_variability", [IOS_HRV]),
                       each("daily_totals", [IOS_DT_18, IOS_DT_19, IOS_DT_20])),
        "hrv": {IOS_HRV["uuid"]: "sdnn"},
    },
    {
        "name": "protocol-1-1-accepted",
        "level": "must",
        "about": "A body with \"protocol\": \"1.1\" and fields a 1.0 receiver does not know. Major version 1: "
                 "read it as 1.x, ignore what you do not know, and store the record as it arrived.",
        "secret": SECRET,
        "requests": [ok(PROTOCOL_1_1)],
        "state": state(each("steps", [STEPS_1_1]), each("daily_totals", [DT_18, DT_19, DT_20_A])),
    },
    {
        "name": "protocol-2-refused",
        "level": "must",
        "about": "A body with \"protocol\": \"2.0\", correctly signed. A 1.x receiver MUST NOT read it as 1.x, "
                 "so nothing is stored, and SHOULD answer 400 so the user sees the failure.",
        "secret": SECRET,
        "requests": [{"body": PROTOCOL_2, "signature": sign(SECRET, PROTOCOL_2),
                      "expect": {"status": 400, "status_level": "should", "signature": "valid"}}],
        "state": state(),
    },
    {
        "name": "wrong-secret",
        "level": "must",
        "about": "Signed with another receiver's secret: 401, and nothing is stored.",
        "secret": SECRET,
        "requests": [refused(SYNC_1842, sign(OTHER_SECRET, SYNC_1842), "wrong")],
        "state": state(),
    },
    {
        "name": "missing-signature",
        "level": "must",
        "about": "No X-Signature header on a receiver that has a secret: 401.",
        "secret": SECRET,
        "requests": [refused(SYNC_1842, None, "missing")],
        "state": state(),
    },
    {
        "name": "body-re-serialised",
        "level": "must",
        "about": "The signature of sync 1842 on the same JSON written again with other spacing and key order, as "
                 "a framework that parses and serialises before the check would see it: 401. Verify over the raw "
                 "bytes as they arrived.",
        "secret": SECRET,
        "requests": [refused(RESERIALISED, sign(SECRET, SYNC_1842), "wrong")],
        "state": state(),
    },
    {
        "name": "signature-without-prefix",
        "level": "must",
        "about": "The right hex without sha256= in front: the header is compared whole, so 401.",
        "secret": SECRET,
        "requests": [refused(ANDROID_PING, sign(SECRET, ANDROID_PING)[len("sha256="):], "wrong")],
        "state": state(),
    },
    {
        "name": "hex-secret-used-as-text",
        "level": "must",
        "about": "A secret that looks like hex is used as text: its UTF-8 bytes are the key.",
        "secret": HEX_SECRET,
        "requests": [ok(ANDROID_PING, HEX_SECRET)],
        "state": state(),
    },
    {
        "name": "hex-secret-decoded",
        "level": "must",
        "about": "The same secret hex-decoded into 32 bytes gives another signature: 401.",
        "secret": HEX_SECRET,
        "requests": [refused(ANDROID_PING, HEX_DECODED_SIGNATURE, "wrong")],
        "state": state(),
    },
    {
        "name": "non-ascii-secret",
        "level": "must",
        "about": "A secret typed by hand with letters outside ASCII. The key is the secret's UTF-8 bytes, not "
                 "Latin-1 or a platform default.",
        "secret": NON_ASCII_SECRET,
        "requests": [ok(ANDROID_PING, NON_ASCII_SECRET)],
        "state": state(),
    },
    {
        "name": "signature-uppercase-hex",
        "level": "must",
        "about": "The right HMAC written in uppercase hex. The apps write lowercase and the header is compared "
                 "whole: 401.",
        "secret": SECRET,
        "requests": [refused(ANDROID_PING, "sha256=" + sign(SECRET, ANDROID_PING)[len("sha256="):].upper(), "wrong")],
        "state": state(),
    },
    {
        "name": "signed-but-not-an-object",
        "level": "may",
        "about": "Signed correctly, but the body is a JSON array. The apps never send this. A receiver MAY answer "
                 "400 (transport.md), as the Home Assistant integration, the Stack and the reference receivers "
                 "do; this case checks that choice.",
        "secret": SECRET,
        "requests": [invalid("[" + ANDROID_PING + "]", 400)],
        "state": state(),
    },
    {
        "name": "protocol-null",
        "level": "must",
        "since": "1.2.0",
        "about": "\"protocol\": null, which no sender writes. A receiver MUST read it as a body without "
                 "protocol, so as 1.x: answer 2xx and store the payload.",
        "secret": SECRET,
        "requests": [invalid(PROTOCOL_NULL, 200)],
        "state": state(each("steps", [STEPS]), each("daily_totals", [DT_18, DT_19, DT_20_A])),
    },
    {
        "name": "body-with-bom",
        "level": "may",
        "since": "1.2.0",
        "about": "A body with a UTF-8 byte order mark (EF BB BF) in front, signed over all of its bytes, the "
                 "mark included, and given in body_base64. A sender must not write one. A receiver MAY skip "
                 "the mark and read the rest, "
                 "as the reference receivers do; this case checks that choice. A receiver that does not skip "
                 "it answers 400.",
        "secret": SECRET,
        "requests": [invalid(WITH_BOM, 200)],
        "state": state(each("steps", [STEPS]), each("daily_totals", [DT_18, DT_19, DT_20_A])),
    },
    {
        "name": "body-not-utf8",
        "level": "must",
        "since": "1.2.0",
        "about": "A correctly signed body with a byte that is not UTF-8: the exercise title in Latin-1. It is in "
                 "body_base64, since such bytes cannot be a JSON string. A receiver MUST NOT store anything "
                 "from it, also not with the byte replaced, and SHOULD answer 400.",
        "secret": SECRET,
        "requests": [invalid(NOT_UTF8, 400, "should")],
        "state": state(),
    },
    {
        "name": "body-nan-or-infinity",
        "level": "must",
        "since": "1.2.0",
        "about": "Three correctly signed bodies with NaN, Infinity and -Infinity where a number belongs. They "
                 "are not JSON (RFC 8259), though some parsers take them: a receiver MUST NOT store anything "
                 "from them and SHOULD answer 400.",
        "secret": SECRET,
        "requests": [invalid(body, 400, "should") for body in NOT_A_NUMBER],
        "state": state(),
    },
    {
        "name": "body-cut-off",
        "level": "must",
        "since": "1.2.0",
        "about": "A correctly signed body that stops halfway, so it is not JSON: nothing is stored, and a "
                 "receiver SHOULD answer 400.",
        "secret": SECRET,
        "requests": [invalid(CUT_OFF, 400, "should")],
        "state": state(),
    },
    {
        "name": "body-lone-surrogate",
        "level": "must",
        "since": "1.3.0",
        "about": "Four correctly signed bodies with half a surrogate pair written as an escape: the first half "
                 "alone in a value (\"\\ud83c\"), the second half alone, the two halves the wrong way round, "
                 "and one in a name. The grammar of JSON lets them through, but they are not valid Unicode and "
                 "cannot be written as UTF-8, so they cannot be stored. A receiver MUST NOT store anything from "
                 "them, MUST answer every one, and SHOULD answer 400.",
        "secret": SECRET,
        "requests": [invalid(body, 400, "should") for body in LONE_SURROGATES],
        "state": state(),
    },
    {
        "name": "surrogate-pair-escaped",
        "level": "must",
        "since": "1.3.0",
        "about": "An exercise title that ends in a runner, U+1F3C3, written as the two escapes "
                 "\"\\ud83c\\udfc3\". Both halves in order are one character, and valid: the record is stored "
                 "with the character. A receiver that refuses every surrogate escape refuses text that the "
                 "apps can send.",
        "secret": SECRET,
        "requests": [ok(RUNNER_SYNC)],
        "state": state(each("exercise", [EXERCISE_RUNNER]), each("daily_totals", [DT_18, DT_19, DT_20_A])),
    },
    {
        "name": "body-number-beyond-a-double",
        "level": "must",
        "since": "1.3.0",
        "about": "Three correctly signed bodies with a number that no finite IEEE 754 double holds: 1e400, "
                 "-1e400 and a 1 followed by 400 zeros. A parser reads them as infinity, as null, or exactly, "
                 "and no two receivers then hold the same. A receiver MUST NOT store anything from them and "
                 "SHOULD answer 400.",
        "secret": SECRET,
        "requests": [invalid(body, 400, "should") for body in BEYOND_A_DOUBLE],
        "state": state(),
    },
    {
        "name": "nesting-64-levels",
        "level": "must",
        "since": "1.3.0",
        "about": "A sync with a field it does not know, whose arrays go 63 deep. The body's own object is level "
                 "1, so the innermost array is level 64, the deepest a receiver reads. It holds a string full "
                 "of brackets, which are text and not levels. Answer 2xx and store the payload. No conforming "
                 "sender nests deeper than 32.",
        "secret": SECRET,
        "requests": [invalid(DEEPEST_READ, 200)],
        "state": state(each("steps", [STEPS]), each("daily_totals", [DT_18, DT_19, DT_20_A])),
    },
    {
        "name": "nesting-65-levels",
        "level": "must",
        "since": "1.3.0",
        "about": "The same sync with a 65th level, once as arrays and once as objects. A receiver MUST NOT "
                 "store anything from a body nested deeper than 64 levels, MUST answer it, and SHOULD answer "
                 "400: a parser, or the code that walks what it parsed, runs out of stack on a body like this "
                 "with ten thousand levels.",
        "secret": SECRET,
        "requests": [invalid(body, 400, "should") for body in TOO_DEEP],
        "state": state(),
    },
    {
        "name": "body-name-twice",
        "level": "must",
        "since": "1.4.0",
        "about": "Four correctly signed bodies in which one object has the same name twice: sequence at the "
                 "top, count inside a record, source once as it is and once written with an escape "
                 "(\"\\u0073ource\"), and a name in an object two levels down that a receiver does not read. The "
                 "grammar of JSON lets them through, and one parser keeps the first of the two where another "
                 "keeps the last, so two programs that check the same signature read two payloads. A receiver "
                 "MUST NOT store anything from them, and SHOULD answer 400.",
        "secret": SECRET,
        "requests": [invalid(body, 400, "should") for body in NAME_TWICE],
        "state": state(),
    },
]


CASES = [with_clocks(case) for case in CASES]


# ------------------------------------------------------------------ sender cases

ANDROID_TYPE = "application/json; charset=utf-8"
IOS_TYPE = "application/json"


def sent(name: str, about: str, body: str | bytes, failed: tuple[str, ...] = (), *, secret: str = SECRET,
         signature: str | None = "", content_type: str = ANDROID_TYPE, url: str | None = None,
         since: str | None = None, warned: tuple[str, ...] = ()) -> dict:
    """One request a sender made, the checks of check_sender.py it fails and the ones that warn. No failed
    check is a pass. signature "" means the right one; None means the request has no X-Signature."""
    request: dict = {"body_base64": base64.b64encode(body).decode("ascii")} if isinstance(body, bytes) else {"body": body}
    request["signature"] = sign(secret, body) if signature == "" else signature
    request["content_type"] = content_type
    if url:
        request["url"] = url
    case = {"name": name, "about": about, "secret": secret, "request": request,
            "expect": {"verdict": "fail" if failed else "pass", "failed": list(failed), "warned": list(warned)}}
    return {**case, "since": since} if since else case


def changed(body: str, **fields: object) -> str:
    """An Android body with top-level fields set, or left out when the value is ...."""
    payload = {**json.loads(body), **fields}
    return android_json({k: v for k, v in payload.items() if v is not ...})


STEPS_NO_UUID = {k: v for k, v in STEPS.items() if k != "uuid"}
STEPS_NO_ZONE = {**STEPS, "start_time": "2026-11-20T06:00:00"}

SENDER_CASES = [
    sent("android-sync", "A Health Connect sync as the Android app writes it.", SYNC_1842),
    sent("ios-sync", "A sync as the iOS app writes it, with Content-Type application/json.", IOS_SYNC_42,
         content_type=IOS_TYPE),
    sent("android-screen-time", "A Screen Time payload. slots[].start carries the phone's offset; every other "
         "time is UTC with Z.", SCREEN_TIME),
    sent("android-test-ping", "A test ping: test true, no records, no sequence.", ANDROID_PING),
    sent("ios-test-ping", "The iOS test ping.", IOS_PING, content_type=IOS_TYPE),
    sent("heartbeat", "A heartbeat: a writeback block and nothing to act on. It needs no sequence.", HEARTBEAT),
    sent("deletion", "A deletion payload: deleted_records and no records.", DELETION_2103),
    sent("deletion-with-writeback", "A deletion payload with a writeback block. It is not a heartbeat, so it "
         "carries sequence.", DELETION_2103_RECEIVE),
    sent("backfill-empty-window", "The one payload of an empty backfill window.", BACKFILL_EMPTY),
    sent("buckets", "A sync with buckets. A bucket has no uuid.", BUCKETS_1846),
    sent("non-ascii-secret", "Signed with a secret outside ASCII, keyed as its UTF-8 bytes. It was typed by hand "
         "and has 23 characters, which is worth a warning to the user.", ANDROID_PING,
         secret=NON_ASCII_SECRET, warned=("secret",)),
    sent("hex-secret-used-as-text", "Signed with a secret that looks like hex, used as its text.", ANDROID_PING,
         secret=HEX_SECRET),
    sent("plain-http-at-home", "Plain http to a private address. An address does not prove a network: the same "
         "one exists on every home, hotel and office network. Plain http goes only to an address the user entered "
         "or confirmed as http://, and is held back off the network the user confirmed for it. One request shows "
         "neither: a warning.", SYNC_1842, warned=("url",), url="http://192.168.1.10:8765/"),
    sent("plain-http-to-the-internet", "Plain http to a public address: the same warning.", SYNC_1842,
         warned=("url",), url="http://203.0.113.7/life-dashboard"),
    sent("another-sender", "A sender that is not a Life Dashboard app, with a source of its own and method on "
         "its heart rate variability.", OTHER_SYNC, content_type=IOS_TYPE, since="1.2.0"),
    sent("hrv-without-method-from-an-app", "The apps do not send method yet. A receiver reads it from their "
         "source, so this passes with a warning.", SYNC_HRV, warned=("hrv-method",), since="1.2.0"),
    sent("hrv-bucket-without-method-from-an-app", "The same for a bucket of heart rate variability from an app.",
         SYNC_HRV_BUCKETS, warned=("hrv-method",), since="1.3.0"),
    sent("another-sender-hrv-buckets", "A sender with a source of its own that says the method of its heart rate "
         "variability on a bucket.", OTHER_SYNC_HRV_BUCKETS, content_type=IOS_TYPE, since="1.3.0"),
    sent("another-sender-exercise", "A run from a sender with a source of its own, with a canonical name as its "
         "type.", OTHER_SYNC_RUN, content_type=IOS_TYPE, since="1.3.0"),
    sent("another-sender-exercise-core-training", "core_training, a canonical name of its own from specification 1.4: "
         "it is not calisthenics.", other_sync(daily_totals=[OTHER_DAY], exercise=[{**OTHER_RUN, "type": "core_training"}]),
         content_type=IOS_TYPE, since="1.4.0"),
    sent("another-sender-exercise-other-workout", "An activity no canonical name fits: other_workout, and what the "
         "sender knows more under a key it controls.", OTHER_SYNC_RUN_OTHER, content_type=IOS_TYPE, since="1.3.0"),
    sent("nesting-32-levels", "Arrays 31 deep inside the body's object: level 32, the deepest a sender nests.",
         with_field(STEPS_SYNC, '"deep":' + nested(31)), since="1.3.0"),
    sent("timestamp-fraction-9-digits", "A fraction of 9 digits, the most a time has.",
         changed(SYNC_1843, timestamp="2026-11-20T07:30:01.907118306Z"), since="1.3.0"),

    sent("signature-wrong-secret", "Signed with another secret.", SYNC_1842, ("signature",),
         signature=sign(OTHER_SECRET, SYNC_1842)),
    sent("signature-missing", "No X-Signature, though the address has a secret.", SYNC_1842, ("signature",),
         signature=None),
    sent("signature-without-prefix", "The hex without sha256= in front.", ANDROID_PING, ("signature",),
         signature=sign(SECRET, ANDROID_PING)[len("sha256="):]),
    sent("signature-uppercase-hex", "The HMAC in uppercase hex.", ANDROID_PING, ("signature",),
         signature="sha256=" + sign(SECRET, ANDROID_PING)[len("sha256="):].upper()),
    sent("hex-secret-decoded", "The secret was hex-decoded into bytes before it was used as the key.",
         ANDROID_PING, ("signature",), secret=HEX_SECRET, signature=HEX_DECODED_SIGNATURE),
    sent("body-re-serialised", "Signed, then parsed and written again with other spacing: the signature is "
         "over other bytes than the ones sent.", RESERIALISED, ("signature",), signature=sign(SECRET, SYNC_1842)),
    sent("body-with-bom", "A UTF-8 byte order mark in front of the body, signed over all bytes.", WITH_BOM, ("bom",)),
    sent("body-not-utf8", "A title written in Latin-1.", NOT_UTF8, ("utf-8",)),
    sent("body-nan", "NaN where a number belongs.", NOT_A_NUMBER[0], ("json",)),
    sent("body-is-an-array", "The payload wrapped in an array.", "[" + ANDROID_PING + "]", ("object",)),
    sent("timestamp-missing", "No timestamp.", changed(SYNC_1843, timestamp=...), ("required",)),
    sent("source-missing", "No source.", changed(SYNC_1843, source=...), ("required",)),
    sent("source-not-an-identifier", "A source that is not a lowercase identifier.",
         changed(SYNC_1843, source="My Health App"), ("source",)),
    sent("screen-time-under-another-source", "Screen Time days in a payload whose source is not screen_time.",
         changed(SCREEN_TIME, source="com.example.healthapp"), ("source",)),
    sent("records-under-screen-time", "A steps record in a payload with source screen_time.",
         changed(STEPS_SYNC, source="screen_time"), ("source",)),
    sent("own-source-hrv-without-method", "A sender with a source of its own that leaves method out of its "
         "heart rate variability.", OTHER_SYNC_NO_METHOD, ("hrv-method",), content_type=IOS_TYPE, since="1.2.0"),
    sent("hrv-method-unknown", "A method that is neither rmssd nor sdnn.",
         OTHER_SYNC.replace('"method": "sdnn"', '"method": "lnrmssd"'), ("hrv-method",), content_type=IOS_TYPE,
         since="1.2.0"),
    sent("own-source-hrv-bucket-without-method", "A sender with a source of its own that leaves method out of a "
         "bucket of heart rate variability.", OTHER_SYNC_HRV_BUCKETS_NO_METHOD, ("hrv-method",), content_type=IOS_TYPE,
         since="1.3.0"),
    sent("own-source-exercise-code", "A sender with a source of its own that sends Health Connect's number as the "
         "type of an exercise. The number has that meaning only from health_connect.", OTHER_SYNC_RUN_CODE,
         ("exercise-type",), content_type=IOS_TYPE, since="1.3.0"),
    sent("own-source-exercise-iphone-value", "The iPhone's hiit, which is not a canonical name: that is "
         "high_intensity_interval_training.", OTHER_SYNC_RUN_IPHONE_WORD, ("exercise-type",), content_type=IOS_TYPE,
         since="1.3.0"),
    sent("own-source-exercise-own-word", "A word of the sender's own as the type of an exercise.",
         OTHER_SYNC_RUN_OWN_WORD, ("exercise-type",), content_type=IOS_TYPE, since="1.3.0"),
    sent("nesting-33-levels", "Arrays 32 deep inside the body's object: level 33, one more than a sender nests.",
         with_field(STEPS_SYNC, '"deep":' + nested(32)), ("nesting",), since="1.3.0"),
    sent("body-lone-surrogate", "Half a surrogate pair in a string, written as an escape.", LONE_SURROGATES[0],
         ("json",), since="1.3.0"),
    sent("body-number-beyond-a-double", "1e400 where a number belongs: no finite double holds it.",
         BEYOND_A_DOUBLE[0], ("json",), since="1.3.0"),
    sent("timestamp-with-offset", "timestamp written with an offset instead of in UTC with Z.",
         changed(SYNC_1843, timestamp="2026-11-20T08:30:01.907+01:00"), ("times",)),
    sent("timestamp-lowercase", "timestamp with a lower case t and z.",
         changed(SYNC_1843, timestamp="2026-11-20t07:30:01.907z"), ("times",), since="1.3.0"),
    sent("timestamp-with-a-space", "timestamp with a space where the T belongs.",
         changed(SYNC_1843, timestamp="2026-11-20 07:30:01.907Z"), ("times",), since="1.3.0"),
    sent("timestamp-fraction-10-digits", "timestamp with a fraction of 10 digits.",
         changed(SYNC_1843, timestamp="2026-11-20T07:30:01.9071183061Z"), ("times",), since="1.3.0"),
    sent("record-time-on-a-day-that-does-not-exist", "A start_time on 30 February.",
         changed(STEPS_SYNC, steps=[{**STEPS, "start_time": "2026-02-30T06:00:00Z"}]), ("times",), since="1.3.0"),
    sent("record-time-without-zone", "A start_time without Z.",
         changed(STEPS_SYNC, steps=[STEPS_NO_ZONE]), ("times",)),
    sent("record-without-uuid", "A steps record without uuid.", changed(STEPS_SYNC, steps=[STEPS_NO_UUID]), ("uuid",)),
    sent("uuid-twice", "Two different records under one uuid in one payload.",
         changed(STEPS_SYNC, steps=[STEPS, {**STEPS_OLD, "uuid": STEPS["uuid"]}]), ("unique-uuid",)),
    sent("sequence-missing", "A sync without sequence.", changed(SYNC_1843, sequence=...), ("sequence",)),
    sent("sequence-as-text", "sequence as a string.", changed(SYNC_1843, sequence="1843"), ("sequence",)),
    sent("sequence-too-large", "sequence 9007199254740992, one more than 2^53 - 1.", odd_sequence(2 ** 53),
         ("sequence",), since="1.3.0"),
    sent("sequence-negative", "sequence -1.", odd_sequence(-1), ("sequence",), since="1.3.0"),
    sent("sequence-with-a-fraction", "sequence 1850.5.", odd_sequence(1850.5), ("sequence",), since="1.3.0"),
    sent("sequence-with-a-decimal-point", "sequence 1845.0. A receiver reads it as 1845, but a sender writes "
         "digits only.", odd_sequence(1845.0), ("sequence",), since="1.3.0"),
    sent("test-ping-with-records", "test true next to a steps record.",
         changed(ANDROID_PING, steps=[STEPS]), ("test-ping",)),
    sent("protocol-2", "A body that says protocol 2.0: not a 1.x body.", PROTOCOL_2, ("protocol",)),
    sent("protocol-null", "\"protocol\": null instead of leaving the field out.", PROTOCOL_NULL, ("protocol",),
         warned=("absent",)),
    sent("deletion-without-type", "A deleted_records entry without type.",
         changed(DELETION_2103, deleted_records=[{"uuid": HR_DELETED_RECORD}]), ("deletions",)),
    sent("name-twice", "sequence twice in the body's object. One parser keeps the first and another the last, so "
         "a sender never writes one name twice in one object.", NAME_TWICE[0], ("names",), since="1.4.0"),
    sent("name-twice-in-a-record", "count twice inside a steps record.", NAME_TWICE[1], ("names",), since="1.4.0"),
    sent("name-twice-with-an-escape", "app_version twice with one value, the second time written with an escape: "
         "the names are compared as they read, and the same value twice is still a name twice.",
         with_field(STEPS_SYNC, f'"\\u0061pp_version":"{ANDROID_VERSION}"'), ("names",), since="1.4.0"),
    sent("content-type-text", "Content-Type text/plain.", SYNC_1842, ("content-type",), content_type="text/plain"),
    sent("count-as-text", "A steps count as a string. Only the schema catches it, so this case needs "
         "jsonschema.", changed(STEPS_SYNC, steps=[{**STEPS, "count": "412"}]), ("schema",)),
]


# ------------------------------------------------------------------ malformed bodies

def levels(text: str) -> int:
    """How many arrays and objects lie inside each other in a JSON text. A bracket in a string is text."""
    level, deepest, in_string, escaped = 0, 0, False, False
    for character in text:
        if in_string:
            in_string, escaped = escaped or character != '"', not escaped and character == "\\"
        elif character == '"':
            in_string = True
        elif character in "[{":
            level += 1
            deepest = max(deepest, level)
        elif character in "]}":
            level -= 1
    return deepest


def answered(body: bytes) -> int:
    """The status a receiver gives a correctly signed body: 200 when it is a JSON object of protocol 1.x
    as R29, R39 and R42 read it, else 400. The two choices the specification leaves open are made as
    the reference receivers make them: one byte order mark is skipped, and JSON that is not an object
    gets 400. Written apart from the receivers, so that it checks them."""
    def refuse(text: str) -> float:
        raise ValueError(text)

    def finite(text: str) -> float:
        return float(text) if math.isfinite(float(text)) else refuse(text)

    def once(members: list[tuple[str, object]]) -> dict:
        names = [name for name, _ in members]
        return dict(members) if len(set(names)) == len(names) else refuse("a name twice in one object")

    try:
        text = body.decode("utf-8").removeprefix("\ufeff")
        if levels(text) > 64:
            return 400
        payload = json.loads(text, parse_constant=refuse, parse_float=finite, parse_int=finite, object_pairs_hook=once)
        json.dumps(payload, ensure_ascii=False).encode("utf-8")
    except ValueError:
        return 400
    if not isinstance(payload, dict):
        return 400
    protocol = payload.get("protocol")
    return 200 if protocol is None or (isinstance(protocol, str) and protocol.split(".")[0] == "1") else 400


def compact(payload: object) -> str:
    return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


# Three small payloads that hold every shape a receiver acts on: deletions, a bucket, a day, records,
# a night with stages, and for the iPhone a night and a period it built itself.
FUZZ_ANDROID = {
    "timestamp": "2026-11-20T07:15:02.481Z", "app_version": ANDROID_VERSION, "source": "health_connect", "sequence": 1842,
    "deleted_records": [{"type": "nutrition", "uuid": MEAL["uuid"]}],
    "heart_rate": [{k: v for k, v in HR_0858.items() if k != "sources"}],
    "daily_totals": [{"date": "2026-11-20", "steps": 1204, "floors_climbed": 1.0}],
    "steps": [{k: v for k, v in STEPS.items() if k != "source"}],
    "sleep": [{"session_end_time": "2026-11-19T23:10:00Z", "duration_seconds": 2400, "uuid": "b3c1d5e7-2a4f-4c6b-8d0e-1f3a5b7c9d2e",
               "stages": [{"stage": "light", "start_time": "2026-11-19T22:30:00Z", "end_time": "2026-11-19T23:10:00Z"}]}],
    "exercise": [{k: EXERCISE[k] for k in ("type", "title", "start_time", "end_time", "uuid", "kcal")}],
    "heart_rate_variability": [{k: v for k, v in HRV_NAMED.items() if k != "source"}],
}
FUZZ_STAGE = {k: IOS_STAGES[1][k] for k in ("stage", "start_time", "end_time", "uuid", "source")}
FUZZ_IOS = {
    "timestamp": "2026-11-20T07:20:11Z", "app_version": IOS_VERSION, "source": "healthkit_ios", "sequence": 42,
    "activity_rings": [{"date": "2026-11-20", "move_kcal": 38.4}], "daily_totals": [{"date": "2026-11-20", "steps": 1234}],
    "sleep": [{"duration_seconds": 2880, "session_end_time": "2026-11-19T23:02:00Z", "source": WATCH, "stages": [FUZZ_STAGE],
               "uuid": ios_derived_uuid("sleep-session:" + FUZZ_STAGE["uuid"])}],
    "menstruation_period": [IOS_PERIOD],
    "deleted_records": [{"type": "sleep", "uuid": FUZZ_STAGE["uuid"]}],
}
FUZZ_SCREEN = {
    "timestamp": "2026-11-20T07:15:04.112Z", "app_version": ANDROID_VERSION, "source": "screen_time", "sequence": 1844,
    "screen_time": [{"date": "2026-11-20", "total_screen_time_minutes": 6, "slot_minutes": 15,
                     "slots": [{"start": "2026-11-20T07:45:00+01:00", "minutes": 6.5}]}],
}
# What a field can hold instead of what belongs there.
JUNK = [None, True, -1, 0.5, 1e300, "", "x", "2026-11-20T07:15:02Z", [], {}, [None], [[]], [{}],
        [{"uuid": "x", "date": "2026-11-20", "bucket_start": "2026-11-20T08:58:00Z"}], {"uuid": 7}]
ODD_NAMES = ["__proto__", "constructor", "prototype", "toString", "hasOwnProperty", "", "\u0000", "a/b#c", "é", "\U0001f3c3"]
ODD_TIMES = [text for _, text, _, _ in TIME_FORMS] + [
    "2026-11-26T18:00:07-00:00", "2026-11-26T18:00:07.5Z", "2026-11-26T18:00:07.Z", "2026-11-26T18:00:07,5Z",
    "2026-11-26T18:00Z", "20261126T180007Z", "2026-11-26T18:00:07+01", "2026-02-30T18:00:07Z", "2024-02-29T18:00:07Z",
    "2023-02-29T18:00:07Z", "0000-01-01T00:00:00Z", "0001-01-01T00:00:00+23:59", "9999-12-31T23:59:59.999999999-23:59",
    "2026-11-26T18:00:07+24:00", "2026-11-26T18:00:07+01:60", " 2026-11-26T18:00:07Z", "2026-11-26T18:00:07Z\n",
    "\uff12026-11-26T18:00:07Z", "1795507805", "+2026-11-26T18:00:07Z", "2026-11-26T18:00:07.530118306Z",
]


def paths(value: object, path: tuple = ()) -> list[tuple]:
    """Where every value in a payload is: the keys and indexes that lead to it."""
    found = [path] if path else []
    for key, inner in (value.items() if isinstance(value, dict) else enumerate(value) if isinstance(value, list) else ()):
        found += paths(inner, (*path, key))
    return found


def replaced(value: object, path: tuple, new: object) -> object:
    """A copy of a payload with the value at a path replaced, or left out when new is ...."""
    if not path:
        return new
    if isinstance(value, list):
        return [replaced(inner, path[1:], new) if index == path[0] else inner for index, inner in enumerate(value)
                if not (index == path[0] and len(path) == 1 and new is ...)]
    return {key: replaced(inner, path[1:], new) if key == path[0] else inner for key, inner in value.items()
            if not (key == path[0] and len(path) == 1 and new is ...)}


def malformed() -> list[tuple[str, str | bytes]]:
    """What each body is, and the body. Text is sent as its UTF-8; bytes as they are."""
    small = {key: FUZZ_ANDROID[key] for key in ("timestamp", "app_version", "source", "sequence", "daily_totals", "steps", "exercise")}
    base = compact(small)

    def field(text: str) -> str:
        return with_field(base, text)

    def top(**fields: object) -> str:
        return compact({**small, **fields})

    out: list[tuple[str, str | bytes]] = []
    # Not JSON, or not an object.
    for text in ["", " ", "null", "true", "0", '"x"', "[]", "[{}]", "{", "}", '{"a":}', '{"a":1,}', "{'a':1}", "{a:1}",
                 '{"a":1}{"b":2}', '{"a":1} x', '{"a":01}', '{"a":+1}', '{"a":.5}', '{"a":1.}', '{"a":0x10}', '{"a":1e}',
                 '{"a":"\t"}', '{"a":"\\x41"}', '{"a":"\\u12"}', '{"a":"\\u12g4"}', '{"a":NaN}', '{"a":Infinity}',
                 '{"a":-Infinity}', '{"a":nan}', '{"a":undefined}', '{"a":None}', '{"a":True}', "/* c */{}", '{"a":1}//c',
                 '{"a":1}\x0c', "\xa0{}", '{"a":"b\nc"}', '{"a" "b"}', '{"a":1 "b":2}', '{,}', '{"a":[1,]}', '{"a":[,1]}']:
        out.append(("not a JSON object", text))
    out += [("an empty object, with JSON's own white space around it", "\r\n\t {} \n"),
            ("the same name twice in one object", '{"sequence":1,"sequence":2,' + base[1:]),
            ("the same record type twice", base[:-1] + ',"steps":[]}')]
    # One name twice in one object (R42), at every depth, and names that only look alike, which are two names.
    out += [("the same name twice in a record", base.replace('"kcal":612.4', '"kcal":612.4,"kcal":1.0')),
            ("the same name twice, with the same value", field('"a":1,"a":1')),
            ("the same name three times", field('"a":1,"b":2,"a":3,"a":4')),
            ("the same name twice, once written with an escape", field('"\\u0073teps":[]')),
            ("the same name twice, both written with an escape, in upper and lower case hex", field('"\\u00e9":1,"\\u00E9":2')),
            ("the same name twice in an object the receiver does not read", field('"x":{"a":{"b":1,"b":2}}')),
            ("the same name twice in an object inside an array", field('"x":[1,{"a":1,"a":2}]')),
            ("the same name twice at level 64", field('"deep":' + nested(62, inner='{"a":1,"a":2}'))),
            ("the empty name twice", field('"x":{"":1,"":2}')),
            ("__proto__ twice", field('"x":{"__proto__":1,"__proto__":2}')),
            ("a name in two objects of one array, which is once in each", field('"x":[{"a":1},{"a":2}]')),
            ("a name in an object and in the object inside it", field('"x":{"a":{"a":1}}')),
            ("two names that differ in case", field('"x":{"a":1,"A":2}')),
            ("two names that look the same, é as one character and as e with an accent", field('"x":{"\u00e9":1,"e\u0301":2}')),
            ("a name that is also a value in the same object", field('"x":{"a":"a","b":"a"}')),
            ("a string that holds what looks like a second name", field('"x":{"a":"\\",\\"a\\":1"}'))]
    for what, data in [("two byte order marks", b"\xef\xbb\xbf\xef\xbb\xbf" + base.encode()),
                       ("UTF-16", base.encode("utf-16")), ("UTF-16 without a byte order mark", base.encode("utf-16-le")),
                       ("an overlong UTF-8 sequence", field('"a":"\x00"').encode().replace(b"\x00", b"\xc0\x80")),
                       ("a surrogate written as three UTF-8 bytes", field('"a":"\x00"').encode().replace(b"\x00", b"\xed\xa0\x80")),
                       ("half a UTF-8 sequence", field('"a":"\x00"').encode().replace(b"\x00", b"\xf0\x9f")),
                       ("a NUL byte in a string", field('"a":"\x00"').encode()),
                       ("a byte 0xFF", base.encode() + b"\xff"), ("a byte order mark at the end", base.encode() + b"\xef\xbb\xbf")]:
        out.append((what, data))
    out += [(f"cut off after {cut} bytes", base.encode()[:cut]) for cut in (1, 2, 17, 60, 200, len(base.encode()) - 1)]
    # Numbers.
    for number in ["-0", "-0.0", "1E5", "1e-400", "-1e-400", "1e308", "1.7976931348623157e308", "1.7976931348623159e308",
                   "1e309", "1e400", "-1e400", "1E+400", "9007199254740993", "-9007199254740993",
                   "123456789012345678901234567890", "1" + "0" * 308, "1" + "0" * 309, "-1" + "0" * 400, "9" * 4400,
                   "0." + "0" * 400 + "1", "1." + "9" * 400, "1e" + "9" * 30, "1e-" + "9" * 30]:
        what = f"the number {number}" if len(number) < 40 else f"a number of {len(number)} characters, {number[:12]}..."
        out += [(what + ", as a figure in a record", base.replace('"kcal":612.4', '"kcal":' + number)),
                (what + ", as the sequence", base.replace('"sequence":1842', '"sequence":' + number))]
    # Strings.
    for escape in ["\\ud83c\\udfc3", "\\uD83C\\uDFC3", "\\udbff\\udfff", "\\ud83c", "\\uD83C", "\\udfc3", "\\udfc3\\ud83c",
                   "\\ud83c\\ud83c\\udfc3", "\\ud83cA", "\\ud83c\\u0041", "\\u0000", "\\uffff", "\\ufeff"]:
        out += [(f"the escape {escape} in a value", base.replace("past the café", escape)),
                (f"the escape {escape} in a uuid", base.replace(STEPS["uuid"], escape)),
                (f"the escape {escape} in a name", field(f'"{escape}":[{{"uuid":"u"}}]'))]
    out.append(("a name of 2,000 characters", field('"' + "k" * 2000 + '":[{"uuid":"u"}]')))
    # Nesting: the body's object is level 1.
    for depth in (63, 64, 65, 1000):
        out += [(f"arrays to level {depth + 1}", field('"deep":' + nested(depth))),
                (f"objects to level {depth + 1}", field('"deep":' + nested(depth, '{"a":', "}", "1"))),
                (f"arrays to level {depth + 3}, inside a record", top(steps=[{**STEPS, "deep": 0}]).replace(
                    '"deep":0', '"deep":' + nested(depth)))]
    out.append(("arrays to level 10,003, inside a record", top(steps=[{**STEPS, "deep": 0}]).replace(
        '"deep":0', '"deep":' + nested(10000))))
    out += [("5,000 arrays that are never closed", field('"deep":' + "[" * 5000)),
            ("5,000 objects that are never closed", field('"deep":' + '{"a":' * 5000)),
            ("5,000 brackets inside a string, which are text", field('"deep":"' + "[{" * 2500 + '"')),
            ("more brackets closed than opened", base + "]}]}")]
    # Names that mean something to JavaScript, as a record type, a uuid, a date, a method and a top-level field.
    for name in ODD_NAMES:
        quoted = json.dumps(name, ensure_ascii=False)
        out += [(f"{quoted} as a record type", top(**{name: [{"count": 1, "uuid": "odd-" + name}]})),
                (f"{quoted} as a uuid, stored and then deleted", top(steps=[{**STEPS, "uuid": name}],
                                                                   deleted_records=[{"type": "steps", "uuid": name}])),
                (f"{quoted} as a date, a bucket_start and a method", top(
                    daily_totals=[{"date": name, "steps": 1}], heart_rate=[{**HR_0858, "bucket_start": name}],
                    heart_rate_variability=[{**HRV_NAMED, "method": name, "uuid": "hrv-" + name}])),
                (f"{quoted} as a top-level field that holds an object", field(f'{quoted}:{{"polluted":true}}'))]
    # protocol, test, sequence and source.
    for value in ["1", "1.9", "1.x", "1.0.0", "2", "2.0", "01.0", "", " 1.0", "1 ", 1, 1.0, 2, True, False, [], {}, ["1.0"]]:
        out.append((f"protocol {json.dumps(value)}", top(protocol=value)))
    for value in ["true", 1, 0, False, None, [], {}]:
        out.append((f"test {json.dumps(value)}, which is not a test ping", top(test=value)))
    out.append(("a test ping that carries records, of which nothing is stored", top(test=True)))
    for value in [0, 1, 2 ** 53 - 1, 2 ** 53, -1, 1842.0, 1842.5, "1842", True, None, [], {}, [1842]]:
        out.append((f"sequence {json.dumps(value)}", top(sequence=value, timestamp="2026-11-20T07:16:00Z")))
    for value in ["screen_time", "healthkit_ios", "com.example.healthapp", "Not An Identifier", "", 7, None, [], {}]:
        out.append((f"source {json.dumps(value)}", top(source=value)))
    # Times, as the timestamp of a payload and inside a night the iPhone built.
    for text in ODD_TIMES:
        out += [(f"the timestamp {json.dumps(text)}", top(timestamp=text, sequence=1)),
                (f"the end of a night as {json.dumps(text)}", compact(replaced(FUZZ_IOS, ("sleep", 0, "session_end_time"), text)))]
    # Figures that overflow when a receiver adds them up.
    huge = {**STEPS_07, "total": 1.5e308, "sample_count": 2 ** 53 - 1, "avg": 1.5e308, "min": -1.7e308, "max": 1.7e308}
    for index in (1, 2, 3):
        out.append((f"a bucket of huge figures, part {index}", top(steps=[{k: v for k, v in huge.items() if k != "complete"}],
                                                                   sequence=1842 + index)))
    out += [("a night that lasts 1e308 seconds", compact(replaced(FUZZ_IOS, ("sleep", 0, "duration_seconds"), 1e308))),
            ("a night that lasts -1e308 seconds", compact(replaced(FUZZ_IOS, ("sleep", 0, "duration_seconds"), -1e308))),
            ("a period that ends before it starts", compact(replaced(FUZZ_IOS, ("menstruation_period", 0, "end_time"),
                                                                     "1970-01-01T00:00:00Z")))]
    # Every field of the three payloads left out, and replaced by what does not belong there.
    for name, payload in (("an Android sync", FUZZ_ANDROID), ("an iOS sync", FUZZ_IOS), ("a Screen Time payload", FUZZ_SCREEN)):
        for number, path in enumerate(paths(payload)):
            where = ".".join(str(part) for part in path)
            if number % 6 == 0:
                out.append((f"{name} without {where}", compact(replaced(payload, path, ...))))
            for index, junk in enumerate(JUNK):
                if (number * 4 + index) % 23 == 0:
                    out.append((f"{name} with {where} {json.dumps(junk)[:30]}", compact(replaced(payload, path, junk))))
    return out


MALFORMED = malformed()


def write(document: dict) -> str:
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def build() -> str:
    return write({
        "version": VECTORS_VERSION,
        "spec": SPEC_VERSION,
        "about": "Requests in the shape and bytes the Life Dashboard apps write, built by vectors/generate.py from "
                 "the apps' documentation and code, not captured from a phone. With their X-Signature, the "
                 "status a receiver answers, and what it holds afterwards. See vectors/README.md.",
        "signature": "X-Signature = \"sha256=\" + lowercase hex(HMAC-SHA256(key = secret as UTF-8, "
                     "message = body as UTF-8))",
        "cases": CASES,
    })


def build_senders() -> str:
    return write({
        "version": SENDER_VECTORS_VERSION,
        "spec": SPEC_VERSION,
        "about": "Requests a sender could make, good and bad, built by vectors/generate.py. Each has the "
                 "verdict of vectors/check_sender.py and the checks it fails. See vectors/README.md.",
        "cases": SENDER_CASES,
    })


def build_malformed() -> str:
    requests = []
    for about, body in MALFORMED:
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        try:  # as text where the bytes are text that a JSON string holds without loss
            request = {"body": data.decode("utf-8")} if not data.startswith(b"\xef\xbb\xbf") else None
        except UnicodeDecodeError:
            request = None
        request = request or {"body_base64": base64.b64encode(data).decode("ascii")}
        requests.append({"about": about, **request, "signature": sign(SECRET, data), "status": answered(data)})
    return write({
        "version": MALFORMED_VERSION,
        "spec": SPEC_VERSION,
        "about": "Correctly signed bodies that no conforming sender writes, built by vectors/generate.py: not "
                 "JSON, numbers that fit no double, half surrogate pairs, deep nesting, a name twice in one "
                 "object, and payloads with every "
                 "field left out or replaced by what does not belong there. Posted in order to one receiver, "
                 "every request gets an HTTP status and the receiver keeps running (R39). status is what the "
                 "reference receivers answer: 200, or 400 where R29, R39, R42 or R16 say so, with a byte order "
                 "mark skipped and JSON that is not an object refused. See vectors/README.md.",
        "secret": SECRET,
        "requests": requests,
    })


def main() -> int:
    parser = argparse.ArgumentParser(description="Build vectors/payloads.json, vectors/senders.json and vectors/malformed.json.")
    parser.add_argument("--check", action="store_true", help="exit 1 when a file differs from what this builds")
    args = parser.parse_args()
    stale = 0
    for path, text, count in ((OUT, build(), len(CASES)), (SENDERS_OUT, build_senders(), len(SENDER_CASES)),
                              (MALFORMED_OUT, build_malformed(), len(MALFORMED))):
        if not args.check:
            path.write_text(text, encoding="utf-8")
            print(f"Wrote {path} with {count} cases.")
        elif path.exists() and path.read_text(encoding="utf-8") == text:
            print(f"{path.name} matches generate.py.")
        else:
            print(f"{path.name} is not what generate.py builds. Run python3 vectors/generate.py and commit it.")
            stale = 1
    return stale


if __name__ == "__main__":
    sys.exit(main())
