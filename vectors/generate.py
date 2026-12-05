#!/usr/bin/env python3
"""Builds vectors/payloads.json and vectors/senders.json.

payloads.json is for receivers: request bodies, their X-Signature, the status a receiver answers and
what it ends up with. senders.json is for senders: requests a sender could make, good and bad, with
the verdict vectors/check_sender.py gives them.

Standard library only, and deterministic: the same script always writes the same bytes.

    python3 vectors/generate.py           # write both files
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
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import hmac
import json
import sys
import uuid as uuidlib
from datetime import datetime
from pathlib import Path

OUT = Path(__file__).with_name("payloads.json")
SENDERS_OUT = Path(__file__).with_name("senders.json")
VECTORS_VERSION = 3
SENDER_VECTORS_VERSION = 1
SPEC_VERSION = "1.1.0"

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

# A payload of an Android version before 1.18.0, which had no sequence yet.
STEPS_BEFORE_SEQUENCE = {"count": 77, "start_time": "2026-11-20T07:00:00Z", "end_time": "2026-11-20T07:20:00Z",
                         "uuid": "5d0e7a34-b8c1-4f62-9a07-e3c4d1f8b526", "source": FITBIT}
NO_SEQUENCE = android_json({
    "timestamp": "2026-11-20T07:20:44.090Z", "timezone": ZONE, "app_version": "1.17.0", "source": "health_connect",
    "daily_totals": [DT_18, DT_19, DT_20_A], "steps": [STEPS_BEFORE_SEQUENCE],
})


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


# ------------------------------------------------------------------ cases

def ok(body: str, secret: str = SECRET) -> dict:
    return {"body": body, "signature": sign(secret, body), "expect": {"status": 200, "signature": "valid"}}


def refused(body: str, signature: str | None, why: str) -> dict:
    return {"body": body, "signature": signature, "expect": {"status": 401, "signature": why}}


def invalid(body: str | bytes, status: int) -> dict:
    """A correctly signed body that no conforming sender writes. Bytes that are not UTF-8 cannot be a
    JSON string, and a byte order mark would be easy to lose in one, so those go in body_base64."""
    request = {"body_base64": base64.b64encode(body).decode("ascii")} if isinstance(body, bytes) else {"body": body}
    return {**request, "signature": sign(SECRET, body), "valid": False,
            "expect": {"status": status, "signature": "valid"}}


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
        "level": "should",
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
        "about": "3001 sends a night and 3002 deletes it. Fitbit writes it again under the same uuid, and the "
                 "first payload of a new install carries it. That payload was built after the deletion, so the "
                 "night is stored again: a deletion does not retire a uuid across installs either.",
        "secret": SECRET,
        "requests": [ok(NIGHT_3001), ok(NIGHT_DELETED_3002), ok(NEW_INSTALL_NIGHT_AGAIN)],
        "state": state(each("steps", [STEPS_24]) + each("sleep", [NIGHT_REVISED]),
                       each("daily_totals", [DT_19, DT_20_D, DT_21, DT_22, DT_23, DT_24])),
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
        "level": "should",
        "about": "A body with \"protocol\": \"2.0\", correctly signed. A 1.x receiver MUST NOT read it as 1.x, "
                 "so nothing is stored, and SHOULD answer 400 so the user sees the failure.",
        "secret": SECRET,
        "requests": [{"body": PROTOCOL_2, "signature": sign(SECRET, PROTOCOL_2),
                      "expect": {"status": 400, "signature": "valid"}}],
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
        "level": "should",
        "since": "1.2.0",
        "about": "A correctly signed body with a byte that is not UTF-8: the exercise title in Latin-1. It is in "
                 "body_base64, since such bytes cannot be a JSON string. A receiver MUST NOT store anything "
                 "from it, also not with the byte replaced, and SHOULD answer 400.",
        "secret": SECRET,
        "requests": [invalid(NOT_UTF8, 400)],
        "state": state(),
    },
    {
        "name": "body-nan-or-infinity",
        "level": "should",
        "since": "1.2.0",
        "about": "Three correctly signed bodies with NaN, Infinity and -Infinity where a number belongs. They "
                 "are not JSON (RFC 8259), though some parsers take them: a receiver MUST NOT store anything "
                 "from them and SHOULD answer 400.",
        "secret": SECRET,
        "requests": [invalid(body, 400) for body in NOT_A_NUMBER],
        "state": state(),
    },
    {
        "name": "body-cut-off",
        "level": "should",
        "since": "1.2.0",
        "about": "A correctly signed body that stops halfway, so it is not JSON: nothing is stored, and a "
                 "receiver SHOULD answer 400.",
        "secret": SECRET,
        "requests": [invalid(CUT_OFF, 400)],
        "state": state(),
    },
]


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
    sent("plain-http-at-home", "Plain http to an address on the user's own network is allowed.", SYNC_1842,
         url="http://192.168.1.10:8765/"),
    sent("plain-http-to-the-internet", "Plain http to a public address. Allowed only when the user asked for "
         "exactly that, which one request does not show: a warning.", SYNC_1842, warned=("url",),
         url="http://203.0.113.7/life-dashboard"),
    sent("another-sender", "A sender that is not a Life Dashboard app, with a source of its own and method on "
         "its heart rate variability.", OTHER_SYNC, content_type=IOS_TYPE, since="1.2.0"),
    sent("hrv-without-method-from-an-app", "The apps do not send method yet. A receiver reads it from their "
         "source, so this passes with a warning.", SYNC_HRV, warned=("hrv-method",), since="1.2.0"),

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
    sent("timestamp-with-offset", "timestamp written with an offset instead of in UTC with Z.",
         changed(SYNC_1843, timestamp="2026-11-20T08:30:01.907+01:00"), ("times",)),
    sent("record-time-without-zone", "A start_time without Z.",
         changed(STEPS_SYNC, steps=[STEPS_NO_ZONE]), ("times",)),
    sent("record-without-uuid", "A steps record without uuid.", changed(STEPS_SYNC, steps=[STEPS_NO_UUID]), ("uuid",)),
    sent("uuid-twice", "Two different records under one uuid in one payload.",
         changed(STEPS_SYNC, steps=[STEPS, {**STEPS_OLD, "uuid": STEPS["uuid"]}]), ("unique-uuid",)),
    sent("sequence-missing", "A sync without sequence.", changed(SYNC_1843, sequence=...), ("sequence",)),
    sent("sequence-as-text", "sequence as a string.", changed(SYNC_1843, sequence="1843"), ("sequence",)),
    sent("test-ping-with-records", "test true next to a steps record.",
         changed(ANDROID_PING, steps=[STEPS]), ("test-ping",)),
    sent("protocol-2", "A body that says protocol 2.0: not a 1.x body.", PROTOCOL_2, ("protocol",)),
    sent("protocol-null", "\"protocol\": null instead of leaving the field out.", PROTOCOL_NULL, ("protocol",),
         warned=("absent",)),
    sent("deletion-without-type", "A deleted_records entry without type.",
         changed(DELETION_2103, deleted_records=[{"uuid": HR_DELETED_RECORD}]), ("deletions",)),
    sent("content-type-text", "Content-Type text/plain.", SYNC_1842, ("content-type",), content_type="text/plain"),
    sent("count-as-text", "A steps count as a string. Only the schema catches it, so this case needs "
         "jsonschema.", changed(STEPS_SYNC, steps=[{**STEPS, "count": "412"}]), ("schema",)),
]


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


def main() -> int:
    parser = argparse.ArgumentParser(description="Build vectors/payloads.json and vectors/senders.json.")
    parser.add_argument("--check", action="store_true", help="exit 1 when a file differs from what this builds")
    args = parser.parse_args()
    stale = 0
    for path, text, count in ((OUT, build(), len(CASES)), (SENDERS_OUT, build_senders(), len(SENDER_CASES))):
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
