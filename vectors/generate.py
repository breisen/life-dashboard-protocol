#!/usr/bin/env python3
"""Builds vectors/payloads.json: request bodies, their X-Signature, and what a receiver ends up with.

Standard library only, and deterministic: the same script always writes the same bytes.

    python3 vectors/generate.py           # write vectors/payloads.json
    python3 vectors/generate.py --check   # exit 1 when the file differs from what this builds

The bodies are not captured from a phone. They are built here from the apps' documentation and
code, and written the way each app's JSON writer writes them: the Android app writes keys in the
order it builds them, without spaces, doubles always with a decimal point and text as raw UTF-8;
the iOS app writes keys sorted, without spaces, every / escaped as \\/, whole doubles without a
decimal point and text as raw UTF-8. The expected state of each case is written out by hand below
from the records that went in, not computed by a receiver.

Every case has a level: "must" when a receiver that meets the MUSTs of the specification passes
it, "should" when it also needs a SHOULD, "may" when it checks a choice the specification leaves
open. vectors/README.md says which rule each case rests on.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import sys
import uuid as uuidlib
from datetime import datetime
from pathlib import Path

OUT = Path(__file__).with_name("payloads.json")
VECTORS_VERSION = 2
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


def sign(secret: str, body: str) -> str:
    """X-Signature: sha256= and the lowercase hex of HMAC-SHA256(secret as UTF-8, body as UTF-8)."""
    return "sha256=" + hmac.new(secret.encode("utf-8"), body.encode("utf-8"), hashlib.sha256).hexdigest()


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
                   deleted: list[dict] | None = None, totals: list[dict] | None = None,
                   records: dict | None = None, diagnostics: dict | None = None) -> str:
    """A Health Connect payload, in the order HealthSyncManager.buildJsonPayload writes it."""
    payload: dict = {"timestamp": timestamp, "timezone": ZONE, "app_version": ANDROID_VERSION,
                     "source": "health_connect", "sequence": sequence}
    payload.update(extra or {})
    if deleted:
        payload["deleted_records"] = deleted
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


def state(records: list[tuple[str, dict]] = (), days: list[tuple[str, dict]] = ()) -> dict:
    """What a receiver holds after a case: records by type and uuid, days by key and date."""
    out: dict = {"records": {}, "days": {}}
    for kind, record in records:
        out["records"].setdefault(kind, {})[record["uuid"]] = record
    for kind, day in days:
        out["days"].setdefault(kind, {})[day["date"]] = day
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
        "requests": [{"body": "[" + ANDROID_PING + "]", "signature": sign(SECRET, "[" + ANDROID_PING + "]"),
                      "expect": {"status": 400, "signature": "valid"}}],
        "state": state(),
    },
]


def build() -> str:
    document = {
        "version": VECTORS_VERSION,
        "spec": SPEC_VERSION,
        "about": "Requests in the shape and bytes the Life Dashboard apps write, built by vectors/generate.py from "
                 "the apps' documentation and code, not captured from a phone. With their X-Signature, the "
                 "status a receiver answers, and what it holds afterwards. See vectors/README.md.",
        "signature": "X-Signature = \"sha256=\" + lowercase hex(HMAC-SHA256(key = secret as UTF-8, "
                     "message = body as UTF-8))",
        "cases": CASES,
    }
    return json.dumps(document, ensure_ascii=False, indent=2) + "\n"


def main() -> int:
    parser = argparse.ArgumentParser(description="Build vectors/payloads.json.")
    parser.add_argument("--check", action="store_true", help="exit 1 when payloads.json differs from what this builds")
    args = parser.parse_args()
    text = build()
    if args.check:
        current = OUT.read_text(encoding="utf-8") if OUT.exists() else ""
        if current != text:
            print(f"{OUT.name} is not what generate.py builds. Run python3 vectors/generate.py and commit it.")
            return 1
        print(f"{OUT.name} matches generate.py.")
        return 0
    OUT.write_text(text, encoding="utf-8")
    print(f"Wrote {OUT} with {len(CASES)} cases.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
