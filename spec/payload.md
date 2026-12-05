# Payload

The body of a request: one JSON object. This page lists every key, its type and its unit. What a receiver does with them is in [behaviour.md](behaviour.md), the requirements are numbered in [Conformance](README.md#conformance), where the two apps differ is in [platforms.md](platforms.md), and [payload.schema.json](../schema/payload.schema.json) is the same information for a machine.

## Contents

- [A complete payload](#a-complete-payload)
- [Kinds of request](#kinds-of-request)
- [Top-level fields](#top-level-fields)
- [Conventions](#conventions)
- [Records](#records)
- [Record types](#record-types)
- [Daily totals](#daily-totals)
- [Buckets](#buckets)
- [Deleted records](#deleted-records)
- [Backfill fields](#backfill-fields)
- [Record metadata](#record-metadata)
- [Screen Time payload](#screen-time-payload)
- [Test ping and heartbeat](#test-ping-and-heartbeat)
- [Diagnostics](#diagnostics)

## A complete payload

A sync from an Android phone with one new steps record, as it arrives:

```json
{
  "timestamp": "2026-12-01T07:15:02.481Z",
  "timezone": "Europe/Amsterdam",
  "app_version": "1.36.0",
  "source": "health_connect",
  "sequence": 1842,
  "daily_totals": [
    { "date": "2026-11-29", "steps": 9874, "distance_meters": 7120.0 },
    { "date": "2026-11-30", "steps": 8421, "distance_meters": 6210.4 },
    { "date": "2026-12-01", "steps": 1204, "distance_meters": 911.6 }
  ],
  "steps": [
    {
      "count": 412,
      "start_time": "2026-12-01T06:00:00Z",
      "end_time": "2026-12-01T07:00:00Z",
      "uuid": "eb52b2c4-e3f7-49f3-8f92-34ca86640305",
      "source": "com.fitbit.FitbitMobile"
    }
  ],
  "_diagnostics": {
    "steps": {
      "permission_granted": true, "page_count": 1, "raw_record_count": 96,
      "raw_min_time": "2026-11-24T07:00:00Z", "raw_max_time": "2026-12-01T07:00:00Z",
      "raw_latest_modified_time": "2026-12-01T07:01:12.904Z",
      "filtered_record_count": 1, "min_time": "2026-12-01T06:00:00Z", "max_time": "2026-12-01T06:00:00Z",
      "last_sync": "2026-12-01T06:46:30.112Z", "error": null, "own_records_skipped": 0,
      "read_from": "2026-11-24T06:46:30.112Z", "lookback_gap_from": null
    }
  }
}
```

An iPhone sends the same shape with `"source": "healthkit_ios"` and without `_diagnostics`. Another sender sends the same shape with a `source` of its own, see [The source field](#the-source-field).

## Kinds of request

A request is one of these. The table is for reading a body; a receiver does not have to tell them apart. It stores nothing when `test` is `true` or the body is a heartbeat (R6), and otherwise applies whatever the payload carries.

| Kind | How to recognise it | Store it? |
|---|---|---|
| Test ping | `"test": true` | No |
| Screen Time payload | `"source": "screen_time"` | Yes, see [Screen Time payload](#screen-time-payload) |
| Backfill payload | `"backfill": true` | Yes, like a sync payload, see [Backfill fields](#backfill-fields). The payload of an empty window has no record arrays |
| Sync payload | Any `source` but `screen_time`, with record arrays | Yes |
| Deletion payload | A health payload with `deleted_records`, `deletions_unavailable` or `records_outside_window` and no record arrays | Apply the deletions, also when it carries a `writeback` block |
| Heartbeat | A health payload with a `writeback` block and none of these: a record array, `daily_totals`, `activity_rings`, `deleted_records`, `deletions_unavailable`, `records_outside_window` | No, see [Test ping and heartbeat](#test-ping-and-heartbeat) |

## Top-level fields

| Field | Type | Present |
|---|---|---|
| `timestamp` | date-time | Always: when the payload was built, on the phone's clock. Receivers order payloads by it where `sequence` cannot (R25, R38), so it follows the grammar under [Times](#times) to the letter. A receiver does not take it past its own clock: it orders by the earlier of the two, the [effective time](behaviour.md#effective-time) (R41) |
| `app_version` | string | Always, except on a test ping from Android before 1.22.0: the sender's own version, such as `"1.36.0"`. Any string: each sender numbers its own releases |
| `source` | string | Always: `health_connect` (Android, health data), `healthkit_ios` (iOS, health data), `screen_time` (screen time), or another sender's own value: [The source field](#the-source-field) |
| `timezone` | string | Sync, deletion, backfill and Screen Time payloads: the phone's IANA time zone when the payload was built, such as `"Europe/Amsterdam"` |
| `sequence` | integer | Sync, deletion, backfill and Screen Time payloads: a counter per install that only goes up, a whole number from 0 to 9007199254740991 (S4), see [behaviour.md](behaviour.md#sequence-and-ordering) |
| One key per [record type](#record-types) | array | Only when it holds at least one record |
| `daily_totals` | array | Sync payloads with records, and backfill payloads, when there are totals and the user did not switch them off: [Daily totals](#daily-totals) |
| `_resolutions` | object | When a series is sent as buckets: [Buckets](#buckets) |
| `deleted_records` | array | When records were deleted: [Deleted records](#deleted-records) |
| `deletions_unavailable` | array of strings | When the payload cannot vouch for the deletions of some types |
| `records_outside_window` | object | Android, when there is something to report |
| `backfill`, `window_start`, `window_end`, `window_complete` | | Backfill payloads only: [Backfill fields](#backfill-fields) |
| `device`, `app_filter`, `screen_time` | | Screen Time payloads only |
| `test`, `message` | | Test pings only |
| `writeback` | object | Test pings, heartbeats, and Android health payloads to the Receive address of the [signed answer](answers.md) |
| `_diagnostics` | object | Android health payloads with records, and the payload of an empty backfill window: [Diagnostics](#diagnostics) |
| `protocol` | string | Never sent by 1.x apps. A body of a later major version carries it, such as `"2.0"`: see [A later major version](README.md#a-later-major-version). `"protocol": null` reads as absent (R30) |

`timestamp` and `source` are the only fields every request has, and `app_version` every request of a current app. A top-level key a receiver does not know is ignored (R4).

### The source field

`source` says which kind of payload this is and which sender built it.

| `source` | Sender | Kind of payload |
|---|---|---|
| `health_connect` | Life Dashboard for Android | Health payload |
| `healthkit_ios` | Life Dashboard for iPhone | Health payload |
| `screen_time` | Life Dashboard for Android, or another sender | [Screen Time payload](#screen-time-payload) |
| Any other value, such as `com.example.healthapp` | Another sender | Health payload |

- **`screen_time` means a Screen Time payload, every other value a health payload.** That is the whole rule for a receiver: it does not need to know a value to read the payload, and it does not reject one it does not know (R4).
- **A sender that is not a Life Dashboard app uses a value of its own** (S11): a lowercase identifier of 2 to 64 characters that matches `^[a-z][a-z0-9_.-]{1,63}$`, the same on every payload it sends, test pings included. It SHOULD start with a name the sender controls, such as a reversed domain name (S16): `com.example.healthapp`, `io.github.someone.sleeplogger`. There is no registry of values; the prefix is what keeps two senders apart.
- **`health_connect` and `healthkit_ios` say more than a name.** A receiver reads the method of `heart_rate_variability` from them (R28), and applies the rules for sessions the iOS app builds itself to `healthkit_ios` only (R21). A payload with another `source` gets neither: its records are upserted on `uuid` like any other, its heart rate variability carries `method` (S12), and the `type` of its exercises is a canonical name (S19).
- **A receiver SHOULD keep `source` with what it stores** (R36), so that a weight from one sender and a weight from another can be told apart later. The `source` inside a record is something else: the app or device that wrote that record on the phone, see [Records](#records).

A sync from another sender:

```json
{
  "timestamp": "2026-12-01T07:15:02Z",
  "timezone": "Europe/Amsterdam",
  "app_version": "0.4.2",
  "source": "com.example.healthapp",
  "sequence": 12,
  "weight": [
    { "kilograms": 75.5, "time": "2026-12-01T07:00:00Z", "uuid": "0b6f3c1e-58a4-4c0a-9d3e-2f1a7c9e4b10" }
  ]
}
```

## Conventions

**Absent, not empty.** A field without a value is left out. The apps do not send `null` for a missing value (the exception is inside `_diagnostics`) and do not send an empty record array. A missing field means unknown, never 0.

**Times.** Every time is an instant in UTC with `Z`: `2026-12-01T06:12:00Z` (S5). Android can add a fraction of 3, 6 or 9 digits (`2026-12-01T08:41:17.203Z`); iOS sends whole seconds. The one time that is not written in UTC is `slots[].start` in a [Screen Time payload](#screen-time-payload), which carries the phone's offset. The exact form, and how a receiver reads it, is under [Times](#times).

On iOS, `duration_seconds` is computed from the exact times before they are cut to whole seconds, so it can differ by one second from `end_time` minus `start_time` as written.

- A record over a period has `start_time` and `end_time`.
- A record at one moment has `time`.
- A sleep session has `session_end_time` and `duration_seconds`. It started at `session_end_time` minus `duration_seconds`.

**Dates.** A `date` is a local day as `YYYY-MM-DD`. iOS cuts days in the phone's zone at the moment the payload was built, the zone named by `timezone`, also for the earlier days in the payload. Android asks Health Connect for local days, and Health Connect places each record by the UTC offset the record was written with; that is the zone of `timezone` unless the user travelled or a record came from a device in another zone. A record that crosses midnight counts in both days, in proportion, on both platforms, so a day's total is not the sum of the records whose `start_time` falls on that date. The exception is `screen_time[].date`, see [Screen Time payload](#screen-time-payload). What this means for a user who travels is under [Which day a record belongs to](#which-day-a-record-belongs-to).

**Numbers.** A field listed as integer is a JSON integer. A field listed as number is a decimal. Android always writes it with a decimal point (`75.0`, `1840.0`), and very small or large values can come in exponent notation (`1.0E-4`). iOS rounds to a fixed number of decimals per field and drops trailing zeros, so `97.0` arrives as `97`. Read every number field as a float. Every number is one a finite double holds (S10): a body with `1e400` in it is refused as a whole ([transport.md](transport.md#parsing-the-body)).

**Units.** Fixed per field and named in the tables below: meters, kilograms, kcal, liters, degrees Celsius, mmHg, mmol/L, percent from 0 to 100. The unit the user or the source app chose does not change them.

### Times

Every time in a payload has one form: the top-level `timestamp`, the times of records, stages, buckets and windows, `last_used`, `slots[].start`, and the times in `metadata`, `records_outside_window` and `_diagnostics`. The form is [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339) with some of its choices taken away, so that every sender writes a time, and every receiver reads it, in the same way:

```
time   = date "T" clock zone
date   = year "-" month "-" day                       ; 4, 2 and 2 digits
clock  = hour ":" minute ":" second [ "." 1*9DIGIT ]  ; 2 digits each
zone   = "Z" / ( "+" / "-" ) hour ":" minute          ; 2 digits each
```

- `year` is `0001` to `9999`, `month` is `01` to `12`, and `day` is a day that month has: `2026-02-30` is not a time.
- `hour` is `00` to `23`, `minute` and `second` are `00` to `59`. There is no `24:00:00` and no leap second `60`.
- The fraction is a `.` and 1 to 9 digits, or it is left out. A tenth digit is not cut off: the string does not match.
- The zone is always there: `Z`, or an offset from UTC with hours `00` to `23`, a colon and minutes `00` to `59`. `-00:00` means the same as `+00:00` and `Z`.
- `T` and `Z` are capitals, the digits are the ASCII digits `0` to `9`, and nothing stands before or after: no space and no line break.

As one regular expression, matched against the whole string. It leaves two checks to code: the year is not `0000`, and the month has that day.

```
^[0-9]{4}-(0[1-9]|1[0-2])-(0[1-9]|[12][0-9]|3[01])T([01][0-9]|2[0-3]):[0-5][0-9]:[0-5][0-9](\.[0-9]{1,9})?(Z|[+-]([01][0-9]|2[0-3]):[0-5][0-9])$
```

| String | Is it a time |
|---|---|
| `2026-12-01T06:12:00Z` | Yes |
| `2026-12-01T06:12:00.5Z`, `2026-12-01T06:12:00.203Z`, `2026-12-01T06:12:00.203417559Z` | Yes: a fraction of 1 to 9 digits |
| `2026-12-01T07:12:00+01:00` | Yes, and the same instant as `2026-12-01T06:12:00Z` |
| `2026-11-30T22:12:00.5-08:00` | Yes, and the same instant as `2026-12-01T06:12:00.5Z` |
| `2026-12-01T06:12:00+00:00`, `2026-12-01T06:12:00-00:00` | Yes, and the same instant as `2026-12-01T06:12:00Z` |
| `2026-12-01T06:12:00` | No: no zone |
| `2026-12-01 06:12:00Z` | No: a space for the `T` |
| `2026-12-01t06:12:00z` | No: lower case |
| `2026-12-01T06:12Z` | No: no seconds |
| `2026-12-01` | No: a date |
| `20261201T061200Z` | No: no separators |
| `2026-12-01T06:12:00+0100`, `2026-12-01T06:12:00+01` | No: an offset without a colon, or without minutes |
| `2026-12-01T06:12:00.Z`, `2026-12-01T06:12:00,5Z` | No: an empty fraction, a comma |
| `2026-12-01T06:12:00.2034175591Z` | No: 10 digits in the fraction |
| `2026-12-01T06:12:60Z`, `2026-12-01T24:00:00Z` | No: a second 60, an hour 24 |
| `2026-02-30T06:12:00Z`, `0000-01-01T00:00:00Z` | No: a day that does not exist, the year 0000 |
| `2026-12-01T06:12:00Z` with a space or a line break before or after it | No |
| `1796105520`, as a string or as a number | No: not this form |

**What a sender writes.** An instant in UTC with `Z` (S5). Android writes no fraction or one of 3, 6 or 9 digits, iOS whole seconds. Only `slots[].start` carries an offset.

**What a receiver does.** A receiver that compares times, to recognise a new install (R19), for a tombstone (R25), for a payload of an earlier install (R38), for an effective time (R41) or for nights that overlap (R21), reads them by this grammar and no other (R40):

- A time is the instant it names. `2026-12-01T07:12:00+01:00` and `2026-12-01T06:12:00Z` are equal, and a time with an offset from a sender that should have written `Z` is still read.
- Compare the instants, never the strings, and to the last digit: `06:12:00.000000001Z` is later than `06:12:00Z`. Keep the whole seconds and the nanoseconds as two integers. A floating-point number of seconds, or a JavaScript `Date`, which stops at milliseconds, calls two different times equal, and then two receivers disagree on which payload is the later one.
- A string that does not match, or a value that is not a string, is a missing time. The receiver does not guess what was meant and does not reject the payload for it. A missing time is not earlier or later than any other, and a payload whose `timestamp` is missing has no [effective time](behaviour.md#effective-time).
- A `timestamp` that reads well and lies in the future is not a missing time. The receiver's own clock at arrival takes its place where payloads are ordered (R41), and the payload is applied.
- A general date parser reads more than this grammar: JavaScript's `Date.parse` takes a time without a zone as local time, and Python's `datetime.fromisoformat` takes a space for the `T`. Check the form first, then compute the instant.

### Which day a record belongs to

A `date` in `daily_totals` and in `activity_rings` is a day in the phone's time zone at the moment the payload was built, and `timezone` names that zone. It is not always the zone the user was in when the data was recorded.

An example. A user walks home in Amsterdam on 1 December from 00:10 to 00:40 local time, which is 23:10 to 23:40 UTC on 30 November. Later that day the user flies to New York, and the phone builds its next payload there, with `"timezone": "America/New_York"`:

```json
"steps": [
  {
    "count": 2400,
    "start_time": "2026-11-30T23:10:00Z",
    "end_time": "2026-11-30T23:40:00Z",
    "uuid": "5d0c7c6e-1c0e-4a43-9d0b-6f0a3f4f8a21",
    "metadata": { "last_modified": "2026-11-30T23:41:02Z", "recording_method": "automatic", "start_zone_offset": "+01:00", "end_zone_offset": "+01:00" }
  }
]
```

- **`daily_totals` from an iPhone** cuts every day in New York time, also the earlier days of the payload. The walk was at 18:10 on 30 November in New York, so its 2400 steps count under `2026-11-30`. A payload built in Amsterdam before the flight counted them under `2026-12-01`: the totals of the same two days change when the phone changes zone.
- **`daily_totals` from Android** follows each record's own offset, the one the source wrote with it. The walk was written with `+01:00`, so it stays under `2026-12-01` wherever the phone is. A record that was written without an offset is placed in the phone's current zone, as on an iPhone.
- **The record** carries no day at all: its times are UTC. Its own offset arrives only from Android, and only when the user switched [record metadata](#record-metadata) on: `metadata.zone_offset` for a record at one moment, `metadata.start_zone_offset` and `metadata.end_zone_offset` for one over a period.

What a receiver SHOULD do (R37):

- Store a `daily_totals` or `activity_rings` day under the `date` the sender gave it. Do not cut days again from the records: the totals count overlapping sources once, and the records do not.
- To give a record a local day, use the record's own offset when it is present: 23:10 UTC with `+01:00` is 00:10 on 1 December. Without one, use the payload's `timezone`, knowing that it is where the phone was when it built the payload: in the example that gives 30 November.
- Never use the UTC date. For anyone east or west of Greenwich it moves the evening or the early morning to the wrong day.

A receiver that knows the user's home zone from its own settings can use that instead of `timezone`.

### Plausible ranges

The [schema](../schema/payload.schema.json) gives these fields a range. A value outside it is almost always a wrong unit or a broken source, so a receiver logs it; it does not refuse the payload for it ([README.md](README.md#the-schema)). The bounds are the ones Health Connect documents as valid for its records, which is all an Android phone can hold, and the same bounds are wide enough for what Apple Health holds.

| Field | Range |
|---|---|
| `percentage` of `body_fat` and of the walking types | 0 to 100 |
| `percentage` of `oxygen_saturation` | Above 1, up to 100. A value of 1 or less is a fraction that was not multiplied by 100: `97.0` is right, `0.97` is not |
| `bpm` of `heart_rate` and `resting_heart_rate` | 1 to 300 |
| `heart_rate_variability_millis` | Above 0. Health Connect holds an RMSSD from 1 to 200; an SDNN from Apple Health can be higher |
| `celsius` of `body_temperature`, `basal_body_temperature` and `sleeping_wrist_temperature`, and `baseline_celsius` | 0 to 100 |
| `kilograms` of `weight`, `lean_body_mass`, `bone_mass` and `body_water_mass` | Above 0, up to 1000 |
| `meters` of `height` | Above 0, up to 3 |
| `systolic` | 20 to 300 |
| `diastolic` | 10 to 300 |
| `mmol_per_liter` | Above 0, up to 50. A value in mg/dL falls outside |
| `rate` of `respiratory_rate` | 0 to 1000 |
| `vo2_ml_per_min_per_kg` | 0 to 100 |
| `kilocalories_per_day` | 0 to 10000 |
| `liters` of `hydration` | 0 to 100 |
| Counts, distances, energy, durations, speeds, power and cadences | 0 or more. `meters` of `elevation_gained` has no bound: Health Connect lets a source write a negative one |

The `avg`, `min` and `max` of a [bucket](#buckets) have the range of the series they summarise.

## Records

A record type is a top-level key that holds an array of records. Every record carries its type's fields and its time, plus:

| Field | Type | Meaning |
|---|---|---|
| `uuid` | string | The record's stable id. The same record keeps its `uuid` every time it is sent (S3). A receiver that stores records keys them on it, per record type (R7). Absent on records from app versions before Android 1.6.0 and iOS 1.1.0, see [behaviour.md](behaviour.md#records-and-uuid) |
| `source` | string | What wrote the record. Android: the package name of the app that wrote it to Health Connect, such as `com.fitbit.FitbitMobile`. iOS: the name Apple Health shows for the app or device, such as `Apple Watch`. On iOS that name is not a stable id: it changes when the user renames a device, and often holds the owner's name. Compare it within one night or one payload, not across months, and treat it as personal data |
| `metadata` | object | Android only, and only when the user switched it on: [Record metadata](#record-metadata) |

The examples below leave these out unless they matter.

On Android, a Health Connect record of `heart_rate`, `speed`, `power`, `cycling_pedaling_cadence`, `steps_cadence` or `skin_temperature` holds many samples. Each sample is sent as its own object, with `<record id>#<epoch milliseconds of the sample>` as its `uuid`:

```json
"heart_rate": [
  { "bpm": 61, "time": "2026-12-01T06:58:00Z", "uuid": "708a76cb-45d3-45ea-9f8b-26d6d55d2692#1796108280000", "source": "com.fitbit.FitbitMobile" }
]
```

On iOS every sample has a `uuid` of its own. `activity_rings` is the one record type without `uuid` and `source`: a day of rings is known by its `date`.

## Record types

"Interval" means `start_time` and `end_time`; "instant" means `time`. The last column says which app sends the type: A for Android, I for iOS.

### Activity

| Key | Fields | Time | Sent by |
|---|---|---|---|
| `steps` | `count` integer | interval | A, I |
| `distance` | `meters` number | interval | A, I |
| `active_calories` | `calories` number, kcal | interval | A, I |
| `total_calories` | `calories` number, kcal | interval | A, I |
| `floors_climbed` | `floors` number | interval | A, I |
| `exercise` | see [Exercise](#exercise) | interval | A, I |
| `elevation_gained` | `meters` number, descents do not subtract | interval | A |
| `wheelchair_pushes` | `count` integer | interval | A |
| `speed` | `meters_per_second` number | instant, per sample | A |
| `power` | `watts` number | instant, per sample | A |
| `cycling_pedaling_cadence` | `rpm` number | instant, per sample | A |
| `steps_cadence` | `steps_per_minute` number | instant, per sample | A |
| `planned_exercise` | see [Planned exercise](#planned-exercise) | interval | A |
| `activity_rings` | see [Activity rings](#activity-rings) | `date` | I |
| `time_in_daylight` | `minutes` number | interval | I |
| `walking_speed` | `meters_per_second` number | interval | I |
| `walking_step_length` | `meters` number | interval | I |
| `walking_asymmetry` | `percentage` number, 0 to 100 | interval | I |
| `walking_double_support` | `percentage` number, 0 to 100 | interval | I |
| `walking_steadiness` | `percentage` number, 0 to 100; `classification`: `ok`, `low`, `very_low`, optional | interval | I |

```json
"steps": [ { "count": 1234, "start_time": "2026-12-01T08:00:00Z", "end_time": "2026-12-01T09:00:00Z" } ],
"distance": [ { "meters": 1523.5, "start_time": "2026-12-01T08:00:00Z", "end_time": "2026-12-01T09:00:00Z" } ],
"active_calories": [ { "calories": 245.3, "start_time": "2026-12-01T08:00:00Z", "end_time": "2026-12-01T09:00:00Z" } ],
"floors_climbed": [ { "floors": 3.0, "start_time": "2026-12-01T07:00:00Z", "end_time": "2026-12-01T07:10:00Z" } ]
```

`walking_speed` is not `speed`: `speed` holds the samples a running or cycling app writes during a workout, `walking_speed` is what an iPhone measures while its owner walks.

#### Exercise

```json
"exercise": [
  {
    "type": "56", "name": "running", "title": "Morning run",
    "start_time": "2026-12-01T07:00:00Z", "end_time": "2026-12-01T08:00:00Z", "duration_seconds": 3600,
    "kcal": 612.4, "meters": 10240.0
  }
]
```

| Field | Type | Meaning |
|---|---|---|
| `type` | string | The activity. Android: Health Connect's [exercise type constant](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord) as a string of digits, `"56"` for running. iOS: the HealthKit activity in snake_case, `"running"`. Another sender: a canonical name (S19). Every value and its meaning is in [exercise-types.md](exercise-types.md) |
| `name` | string | The canonical name of the activity. Android: Health Connect's name for that constant in lower case, such as `"running"` or `"strength_training"`; left out for a constant the app does not know. iOS sends none. Another sender MAY send it, with the same value as its `type` |
| `title` | string | Android: what the user or the recording app called the session. Left out when there is none |
| `duration_seconds` | integer | `end_time` minus `start_time`, pauses included |
| `kcal` | number | Active energy of the session in kcal. Optional, never 0 |
| `meters` | number | Distance of the session in meters. Optional, never 0 |
| `segments` | array | Android: the exercises or sets inside the session, each with `type` (Health Connect's [segment constant](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSegment) as a string of digits), `start_time`, `end_time` and optional `repetitions`. Left out when the recording app wrote none |
| `laps` | array | Android: the laps, each with `start_time`, `end_time` and optional `meters`. Left out when there are none |

`kcal` and `meters` are left out when the session has no such figure, when the figure is 0, when the user does not send active calories or distance, and on Android when the app ran out of time to ask for them in that sync. Read a missing one as unknown: when a stored copy of the same `uuid` has the figure, keep it (R34).

Every activity has one canonical name with one meaning, whichever sender reports it. [exercise-types.md](exercise-types.md#canonical-names) lists the names and says how to read one from `name`, `type` and the payload's `source`.

#### Planned exercise

Android only: a workout a training app planned, from Health Connect's `PlannedExerciseSessionRecord`.

```json
"planned_exercise": [
  {
    "type": "56", "name": "running", "title": "Tempo run",
    "start_time": "2026-12-03T17:30:00Z", "end_time": "2026-12-03T18:15:00Z", "duration_seconds": 2700,
    "has_explicit_time": true,
    "blocks": [
      { "repetitions": 4, "steps": [
        { "type": "46", "phase": "active", "completion_goal": { "type": "distance", "meters": 1000 },
          "performance_targets": [ { "type": "heart_rate", "min_bpm": 150, "max_bpm": 165 } ] },
        { "type": "46", "phase": "recovery", "completion_goal": { "type": "duration", "seconds": 90 } }
      ] }
    ]
  }
]
```

- `type`, `name` and `title` are those of `exercise`. `notes` is optional text.
- `has_explicit_time` is false when the plan only names a day. `start_time` is then noon of that day on the phone, so use the date and `duration_seconds`, not the hour.
- `completed_exercise_uuid` is the `uuid` of the `exercise` record that completed the plan, once there is one.
- `blocks` are the parts in order, each done `repetitions` times and made of `steps`. A step has `type` (a segment constant, as in `segments`), `phase` (`warmup`, `active`, `rest`, `recovery`, `cooldown`, `unknown`), an optional `description`, a `completion_goal` and optional `performance_targets`.

| `completion_goal.type` | Carries |
|---|---|
| `distance` | `meters` |
| `duration` | `seconds` |
| `distance_and_duration` | `meters` and `seconds` |
| `steps` | `steps` |
| `repetitions` | `repetitions` |
| `active_calories`, `total_calories` | `calories`, kcal |
| `manual`, `unknown` | nothing |

| `performance_targets[].type` | Carries |
|---|---|
| `heart_rate` | `min_bpm`, `max_bpm` |
| `speed` | `min_meters_per_second`, `max_meters_per_second` |
| `power` | `min_watts`, `max_watts` |
| `cadence` | `min_per_minute`, `max_per_minute` |
| `weight` | `kilograms` |
| `rate_of_perceived_exertion` | `rpe`, 0 to 10 |
| `amrap`, `unknown` | nothing |

#### Activity rings

iOS only: one record per local day, with what each ring reached and its goal.

```json
"activity_rings": [
  { "date": "2026-12-01", "move_kcal": 412.3, "move_goal_kcal": 500,
    "exercise_minutes": 34, "exercise_goal_minutes": 30, "stand_hours": 9, "stand_goal_hours": 12 }
]
```

Only `date` is always there. A ring without a goal and without progress is left out. An Apple Watch that counts the Move ring in minutes sends `move_minutes` and `move_goal_minutes` instead of the two kcal fields. `"paused": true` marks a day the rings were paused. A day has no `uuid`: the same day comes again whenever it changed, and replaces what is stored for that `date`.

### Body

| Key | Fields | Time | Sent by |
|---|---|---|---|
| `weight` | `kilograms` number | instant | A, I |
| `height` | `meters` number | instant | A, I |
| `body_fat` | `percentage` number, 0 to 100 | instant | A, I |
| `lean_body_mass` | `kilograms` number | instant | A, I |
| `bone_mass` | `kilograms` number | instant | A |
| `body_water_mass` | `kilograms` number | instant | A |
| `body_temperature` | `celsius` number | instant | A, I |
| `basal_metabolic_rate` | `kilocalories_per_day` number | instant | A |
| `body_mass_index` | `kilograms_per_square_meter` number, the body mass index as Apple Health stores it | instant | I |
| `waist_circumference` | `meters` number | instant | I |

```json
"weight": [ { "kilograms": 75.5, "time": "2026-12-01T07:00:00Z" } ],
"body_fat": [ { "percentage": 18.5, "time": "2026-12-01T07:00:00Z" } ],
"body_mass_index": [ { "kilograms_per_square_meter": 23.4, "time": "2026-12-01T07:00:00Z" } ],
"waist_circumference": [ { "meters": 0.84, "time": "2026-12-01T07:00:00Z" } ]
```

### Vitals

| Key | Fields | Time | Sent by |
|---|---|---|---|
| `heart_rate` | `bpm` integer | instant | A, I |
| `resting_heart_rate` | `bpm` integer | instant | A, I |
| `heart_rate_variability` | `heart_rate_variability_millis` number, ms; `method`: `rmssd` or `sdnn`, optional. See [Heart rate variability](#heart-rate-variability) | instant | A, I |
| `blood_pressure` | `systolic` number, `diastolic` number, mmHg; `body_position` and `measurement_location`, optional, see [Context of a reading](#context-of-a-reading) | instant | A, I |
| `blood_glucose` | `mmol_per_liter` number; `relation_to_meal` and `meal_type`, optional, see [Context of a reading](#context-of-a-reading) | instant | A, I |
| `oxygen_saturation` | `percentage` number, 0 to 100 | instant | A, I |
| `respiratory_rate` | `rate` number, breaths per minute | instant | A, I |
| `vo2_max` | `vo2_ml_per_min_per_kg` number | instant | A, I |
| `skin_temperature` | `delta_celsius` number, the change against a baseline; `baseline_celsius` number, optional | instant, per sample | A |
| `sleeping_wrist_temperature` | `celsius` number, the temperature itself | interval | I |
| `breathing_disturbances` | `count` number: disturbances per hour of sleep, a rate with 2 decimals | interval | I |

```json
"resting_heart_rate": [ { "bpm": 58, "time": "2026-12-01T07:00:00Z" } ],
"heart_rate_variability": [ { "heart_rate_variability_millis": 42.5, "time": "2026-12-01T03:10:00Z" } ],
"blood_pressure": [ { "systolic": 120.0, "diastolic": 80.0, "time": "2026-12-01T07:00:00Z" } ],
"oxygen_saturation": [ { "percentage": 98.0, "time": "2026-12-01T07:00:00Z" } ]
```

#### Heart rate variability

`heart_rate_variability_millis` is one field for two measures. Health Connect holds RMSSD, the root mean square of successive differences between heartbeats ([HeartRateVariabilityRmssdRecord](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/HeartRateVariabilityRmssdRecord)). Apple Health holds SDNN, the standard deviation of the intervals between heartbeats ([heartRateVariabilitySDNN](https://developer.apple.com/documentation/healthkit/hkquantitytypeidentifier/heartratevariabilitysdnn)). Both are in milliseconds and both are called heart rate variability, but they are not the same number for the same night, and a series that holds both shows a jump that never happened.

`method` says which one a record holds:

```json
"heart_rate_variability": [
  { "heart_rate_variability_millis": 42.5, "method": "rmssd", "time": "2026-12-01T03:10:00Z" }
]
```

and which one a bucket holds:

```json
"heart_rate_variability": [
  { "bucket_start": "2026-12-01T03:00:00Z", "bucket_end": "2026-12-01T03:15:00Z",
    "sample_count": 3, "avg": 41.8, "min": 38.2, "max": 45.1, "method": "rmssd" }
]
```

| `method` | Meaning |
|---|---|
| `rmssd` | Root mean square of successive differences |
| `sdnn` | Standard deviation of the intervals between normal heartbeats |

- `method` is optional, and the apps do not send it yet (Android 1.36.0, iOS 1.16.0). A sender SHOULD send it (S17), and a sender with a `source` of its own MUST (S12), on records and on buckets.
- A record without `method` is read by the payload's `source`: `health_connect` is RMSSD, `healthkit_ios` is SDNN. For any other `source` the method is unknown.
- A [bucket](#buckets) of `heart_rate_variability` carries `method` in the same way, from version 1.3: the one method of every value that went into it. A sender does not put values of two methods into one bucket, and since a bucket is known by its window alone (R33), it sends one method per window. A bucket without `method` is read by `source`, like a record.
- A receiver SHOULD NOT put both methods into one series (R28). Keep one series per method, or keep the method with every value and every stored window, and do not compare, average or combine across them.

#### Context of a reading

A blood glucose reading means something else after a meal than before one, and a blood pressure reading depends on posture and arm. Four optional fields carry that context:

```json
"blood_glucose": [
  { "mmol_per_liter": 5.4, "relation_to_meal": "before_meal", "meal_type": "breakfast", "time": "2026-12-01T06:45:00Z" }
],
"blood_pressure": [
  { "systolic": 120.0, "diastolic": 80.0, "body_position": "sitting_down", "measurement_location": "left_upper_arm", "time": "2026-12-01T07:00:00Z" }
]
```

| Field | On | Values | In Health Connect | In Apple Health |
|---|---|---|---|---|
| `relation_to_meal` | `blood_glucose` | `unknown`, `general`, `fasting`, `before_meal`, `after_meal` | `BloodGlucoseRecord.relationToMeal` | The metadata key `HKMetadataKeyBloodGlucoseMealTime`: preprandial is `before_meal`, postprandial is `after_meal`. Nothing for `general` or `fasting` |
| `meal_type` | `blood_glucose` | `unknown`, `breakfast`, `lunch`, `dinner`, `snack`, as on `nutrition` | `BloodGlucoseRecord.mealType` | Nothing |
| `body_position` | `blood_pressure` | `unknown`, `standing_up`, `sitting_down`, `lying_down`, `reclining` | `BloodPressureRecord.bodyPosition` | Nothing |
| `measurement_location` | `blood_pressure` | `unknown`, `left_wrist`, `right_wrist`, `left_upper_arm`, `right_upper_arm` | `BloodPressureRecord.measurementLocation` | Nothing |

The values are the names of Health Connect's constants in lower case ([BloodGlucoseRecord](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/BloodGlucoseRecord), [BloodPressureRecord](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/BloodPressureRecord), [MealType](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/MealType)), and for blood pressure the same ones a [reading](answers.md#receive-readings-for-the-phone) carries back to the phone.

No app sends these four today (Android 1.36.0, iOS 1.16.0); they are described here so that an app release can add them. A field that is left out and the value `unknown` mean the same: the source did not say. Health Connect's third field of a glucose record, the specimen source, has no field here.

### Sleep

| Key | Fields | Sent by |
|---|---|---|
| `sleep` | `session_end_time` date-time, `duration_seconds` integer, `stages` array | A, I |

```json
"sleep": [
  {
    "session_end_time": "2026-12-01T06:30:00Z",
    "duration_seconds": 28800,
    "stages": [
      { "stage": "light", "start_time": "2026-11-30T22:30:00Z", "end_time": "2026-11-30T23:00:00Z", "duration_seconds": 1800 },
      { "stage": "deep", "start_time": "2026-11-30T23:00:00Z", "end_time": "2026-12-01T01:00:00Z", "duration_seconds": 7200 }
    ],
    "uuid": "75efaf66-a70d-4f27-b6a8-ef6d529d4cbf",
    "source": "com.fitbit.FitbitMobile"
  }
]
```

This session started at 22:30 UTC on 30 November: `session_end_time` minus `duration_seconds`. `duration_seconds` is the length of the whole session, not the time asleep. Stages can overlap, on iOS between sources and with `in_bed`, so do not add them up as they come: [behaviour.md](behaviour.md#sleep) says how to count each moment once. A night belongs to the local day it ends on, its wake date.

Each stage has `stage`, `start_time`, `end_time` and `duration_seconds`.

| `stage` | Sent by | Meaning |
|---|---|---|
| `light`, `deep`, `rem` | A, I | Asleep, in that stage |
| `sleeping` | A, I | Asleep, stage not known |
| `awake` | A, I | Awake during the session |
| `unknown` | A, I | The source did not say |
| `out_of_bed`, `awake_in_bed` | A | As Health Connect names them |
| `in_bed` | I | The time in bed around the stages. Not a stage: it overlaps the others, so do not add it to the time asleep |

Android sends `"stages": []` for a session whose source wrote no stages. On iOS each stage also carries the `uuid` and `source` of its own sample.

### Nutrition and mindfulness

| Key | Fields | Time | Sent by |
|---|---|---|---|
| `hydration` | `liters` number | interval | A, I |
| `nutrition` | `calories` (kcal), `protein_grams`, `carbs_grams`, `fat_grams`, `name`, `meal_type` and the nutrient fields below, all optional | interval | A, I |
| `mindfulness` | `duration_seconds` integer; `title` string, optional, Android only | interval | A, I |

```json
"nutrition": [
  {
    "calories": 450.0, "protein_grams": 25.0, "carbs_grams": 60.0, "fat_grams": 12.0,
    "name": "Oatmeal with berries", "meal_type": "breakfast",
    "dietary_fibre_g": 6.2, "sugars_g": 9.1, "trans_fat_g": 0.0, "sodium_mg": 180.0, "caffeine_mg": 0.0,
    "start_time": "2026-12-01T07:30:00Z", "end_time": "2026-12-01T07:45:00Z"
  }
]
```

The unit of a nutrient is in the suffix of its key: `_g` grams, `_mg` milligrams, `_mcg` micrograms, `_kcal` kilocalories. A nutrient the source did not write is left out; a real zero is kept. `meal_type` is `breakfast`, `lunch`, `dinner`, `snack` or `unknown`, and only Android sends it.

The nutrient keys: `energy_from_fat_kcal`, `dietary_fibre_g`, `sugars_g`, `saturated_fat_g`, `monounsaturated_fat_g`, `polyunsaturated_fat_g`, `unsaturated_fat_g`, `trans_fat_g`, `cholesterol_mg`, `sodium_mg`, `potassium_mg`, `calcium_mg`, `chloride_mg`, `chromium_mcg`, `copper_mg`, `iodine_mcg`, `iron_mg`, `magnesium_mg`, `manganese_mg`, `molybdenum_mcg`, `phosphorus_mg`, `selenium_mcg`, `zinc_mg`, `vitamin_a_mcg`, `vitamin_b6_mg`, `vitamin_b12_mcg`, `vitamin_c_mg`, `vitamin_d_mcg`, `vitamin_e_mg`, `vitamin_k_mcg`, `thiamin_mg`, `riboflavin_mg`, `niacin_mg`, `pantothenic_acid_mg`, `biotin_mcg`, `folate_mcg`, `folic_acid_mcg`, `caffeine_mg`. The fiber key is spelled `dietary_fibre_g`. iOS sends all of them except `energy_from_fat_kcal`, `unsaturated_fat_g`, `trans_fat_g` and `folic_acid_mcg`.

### Cycle tracking

Both apps send all of these.

| Key | Fields | Time |
|---|---|---|
| `menstruation_period` | none besides the time | interval |
| `menstruation_flow` | `flow`: `light`, `medium`, `heavy`, `unknown` | instant |
| `intermenstrual_bleeding` | none besides the time | instant |
| `ovulation_test` | `result`: `positive`, `high`, `negative`, `inconclusive`, `unknown` | instant |
| `cervical_mucus` | `appearance`: `dry`, `sticky`, `creamy`, `watery`, `egg_white`, `unusual`, `unknown`; `sensation`: `light`, `medium`, `heavy`, `unknown` | instant |
| `sexual_activity` | `protection_used`: `protected`, `unprotected`, `unknown` | instant |
| `basal_body_temperature` | `celsius` number | instant |

```json
"menstruation_flow": [ { "flow": "medium", "time": "2026-11-30T23:00:00Z" } ],
"ovulation_test": [ { "result": "positive", "time": "2026-12-01T08:00:00Z" } ]
```

Flow, intermenstrual bleeding, ovulation tests and cervical mucus are usually logged for a day, and then arrive as that day's local midnight in UTC: the flow above is for 1 December in Amsterdam. Take the day in the zone of `timezone`, or of `metadata.zone_offset` on Android when present, never the UTC date.

## Daily totals

Phone and watch often both record the same steps, so adding up the raw records counts them twice. `daily_totals` carries the totals per day as the platform itself computes them, with overlapping sources counted once. They match what the Health Connect app or the Health app shows.

```json
"daily_totals": [
  { "date": "2026-11-30", "steps": 9874, "distance_meters": 7120.0, "active_calories": 498.4, "total_calories": 2390.1, "floors_climbed": 14.0 },
  { "date": "2026-12-01", "steps": 8421, "distance_meters": 6210.4, "active_calories": 412.0, "total_calories": 2231.5, "floors_climbed": 9.0 }
]
```

| Field | Type | Sent by |
|---|---|---|
| `date` | date | A, I. A local day, midnight to midnight, see [Conventions](#conventions). Always present |
| `steps` | integer | A, I |
| `distance_meters` | number, meters | A, I |
| `active_calories` | number, kcal | A, I |
| `total_calories` | number, kcal | A, I |
| `floors_climbed` | number | A, I |
| `elevation_gained_meters` | number, meters | A |
| `wheelchair_pushes` | integer | A |
| `time_in_daylight_minutes` | number, minutes | I |

- A sync carries today and the two days before. Today's entry is a running total up to the moment of the sync.
- Only the types the user sends appear. A field without data for the day is left out, and so is a day without any field.
- Every payload of one sync carries the same `daily_totals`. On iOS, a payload that waited in the outbox lacks the entry for the day it was built on, which was still growing. A deletion payload and a heartbeat carry none.
- A backfill payload carries the days of its window, see [Backfill fields](#backfill-fields).

Use `daily_totals` for totals per day and the records for detail. How to merge a day that comes again, field by field, is in [behaviour.md](behaviour.md#daily-totals).

## Buckets

The user can have a dense series sent as one value per time window instead of per record. Such a series keeps its key, but its objects have another shape, and `_resolutions` names the window:

```json
"heart_rate": [
  { "bucket_start": "2026-12-01T08:00:00Z", "bucket_end": "2026-12-01T08:01:00Z",
    "sample_count": 58, "avg": 72.4, "min": 66.0, "max": 81.0, "sources": ["com.garmin.android.apps.connectmobile"] }
],
"steps": [
  { "bucket_start": "2026-12-01T08:00:00Z", "bucket_end": "2026-12-01T09:00:00Z",
    "sample_count": 12, "total": 1840.0, "complete": true }
],
"_resolutions": { "heart_rate": "1m", "steps": "1h" }
```

| Field | Type | Meaning |
|---|---|---|
| `bucket_start`, `bucket_end` | date-time | The window, aligned to the clock in UTC: a 15-minute window starts at :00, :15, :30 or :45 |
| `sample_count` | integer | How many records or samples went in |
| `avg`, `min`, `max` | number | Measured series only |
| `total` | number | Accumulated series only |
| `sources` | array of strings | The `source` values of the records that went in. Left out when there are none |
| `method` | string | `heart_rate_variability` only: `rmssd` or `sdnn`, the method of every value that went in. Optional, see [Heart rate variability](#heart-rate-variability) |
| `complete` | `true` | Accumulated series only, and only when the bucket holds every record of the window. Decides how to merge, see [behaviour.md](behaviour.md#buckets) |

- Measured series are averaged: `heart_rate`, `heart_rate_variability`, `oxygen_saturation`, `respiratory_rate`, and on Android `speed`, `power`, `cycling_pedaling_cadence`, `steps_cadence`, `skin_temperature`.
- Accumulated series are summed: `steps`, `distance`, `active_calories`, `total_calories`, and on Android `floors_climbed`, `elevation_gained`, `wheelchair_pushes`.
- `_resolutions` maps each bucketed key to `1m`, `5m`, `15m` or `1h`.

A bucket never carries the raw field of its type, so `"bucket_start" in obj` tells a bucket from a record. A bucket has no `uuid`, no `source` and no `metadata`. An empty window sends nothing: no bucket means nothing was measured, which is not a measured zero. `daily_totals` is not affected by buckets.

## Deleted records

```json
"deleted_records": [
  { "type": "nutrition", "uuid": "abde87cd-1097-47ca-a262-0fdfe0a0b795" }
],
"deletions_unavailable": ["hydration"]
```

| Field | Meaning |
|---|---|
| `deleted_records[].type` | The payload key the record arrived under |
| `deleted_records[].uuid` | The `uuid` it was delivered with. For the Android types sent per sample, the id of the record: the part before `#` |
| `deletions_unavailable` | Payload keys whose deletions this payload cannot vouch for: some may be missing |

Both are absent when there is nothing to report. How to apply them is in [behaviour.md](behaviour.md#deletions).

Android can also name records that changed but fall before the range a sync reads, such as a watch that uploads after more than a week away from the phone:

```json
"records_outside_window": {
  "heart_rate": { "count": 412, "from": "2026-11-14T06:02:11Z", "until": "2026-11-20T12:00:03.114Z" }
}
```

Per payload key: `count` changes that are not in the payload, `from` the time of the oldest, `until` where the range that was read starts. It is information for the user: a backfill of that range sends them. A receiver MAY ignore it.

## Backfill fields

A backfill sends past data in windows of 72 hours, oldest first. Its payloads are sync payloads with four more fields:

```json
"backfill": true,
"window_start": "2026-09-01T07:15:02Z",
"window_end": "2026-09-04T07:15:02Z",
"window_complete": true
```

| Field | Type | Meaning |
|---|---|---|
| `backfill` | `true` | Marks a backfill payload |
| `window_start`, `window_end` | date-time | The window this payload belongs to. Bounds fall at the time of day the backfill started, not at midnight. The last window can be shorter |
| `window_complete` | boolean | `true` on the last payload of a window when every record the phone holds for that window, of every type the window read, has now been sent. Always `false` from iOS |

A window with many records is split over several payloads, all with the same `window_start` and `window_end`, up to 400 on Android. A backfill payload carries `sequence` like any other, and `daily_totals` for the days its window touches. What a receiver may conclude from `window_complete` is in [behaviour.md](behaviour.md#backfill).

## Record metadata

Android only, and only when the user switched it on. Every record then carries what Health Connect knows about it:

```json
"metadata": {
  "last_modified": "2026-12-01T08:41:17.203Z",
  "client_record_id": "sleep-2026-11-30",
  "client_record_version": 4,
  "recording_method": "automatic",
  "device": { "manufacturer": "Google", "model": "Pixel Watch 3", "type": "watch" },
  "start_zone_offset": "+01:00",
  "end_zone_offset": "+01:00"
}
```

| Field | Meaning |
|---|---|
| `last_modified` | When the source last wrote the record. Always present |
| `recording_method` | `active`, `automatic`, `manual` or `unknown`. Always present |
| `client_record_id`, `client_record_version` | The writing app's own id and version for the record, when it gave them |
| `device` | Optional `manufacturer` and `model`, and `type`: `watch`, `phone`, `scale`, `ring`, `head_mounted`, `fitness_band`, `chest_strap`, `smart_display` or `unknown` |
| `zone_offset` | For a record at one moment: the UTC offset the source wrote, such as `+02:00`, or `Z` |
| `start_zone_offset`, `end_zone_offset` | The same for a record over a period |

A sample of a per-sample type carries the metadata of its record.

## Screen Time payload

Android only. A payload of its own, with `"source": "screen_time"`:

```json
{
  "timestamp": "2026-12-01T12:00:00Z",
  "timezone": "Europe/Amsterdam",
  "app_version": "1.36.0",
  "device": "Google Pixel 8",
  "source": "screen_time",
  "sequence": 1843,
  "screen_time": [
    {
      "date": "2026-12-01",
      "total_screen_time_minutes": 180,
      "apps": [
        { "package": "com.instagram.android", "name": "Instagram", "minutes": 45, "last_used": "2026-12-01T11:30:00Z" }
      ],
      "slot_minutes": 15,
      "slots": [
        { "start": "2026-12-01T12:15:00+01:00", "minutes": 12.4,
          "apps": [ { "package": "com.instagram.android", "minutes": 9.1 }, { "package": "com.whatsapp", "minutes": 3.3 } ] }
      ]
    }
  ]
}
```

| Field | Type | Meaning |
|---|---|---|
| `device` | string | The phone's manufacturer and model |
| `app_filter` | string | `blocklist` or `allowlist` when the user sends a selection of apps. Absent without a filter |
| `screen_time` | array | The last 7 days, one object per day |
| `screen_time[].date` | date | The day as the app counts it: by default from 04:00 to 04:00 local time, so use after midnight counts toward the day before. The user can change the hour |
| `screen_time[].total_screen_time_minutes` | integer | Foreground minutes of every app, also the ones a filter leaves out. Whole minutes, rounded down |
| `screen_time[].filtered_screen_time_minutes` | integer | Foreground minutes of the apps that are sent. Only with `app_filter` |
| `screen_time[].apps` | array | Apps with more than one minute that day: `package`, `name`, `minutes` (integer) and `last_used` (date-time). With a filter, only the apps it lets through |
| `screen_time[].slot_minutes` | integer | The length of a slot, always `15`. Present on every day that carries `slots` |
| `screen_time[].slots` | array | The day's use per quarter of an hour, oldest first, only the quarters with use. `[]` means no use that day; a day without the key is not covered by this payload, and a receiver keeps the slots it holds for it (R34) |
| `slots[].start` | date-time | Start of the quarter, written with the phone's UTC offset at that moment (`Z` when the phone is on UTC) |
| `slots[].minutes` | number | Foreground minutes in the quarter, one decimal, every app counted. At most `slot_minutes` |
| `slots[].apps` | array | The apps of the quarter, most used first: `package` and `minutes` (one decimal). No `name`: look it up in the day's `apps` |

Minutes are foreground time. The launcher and the system UI are left out. An app with a minute or less in a day is left out of that day's `apps` but still counted in `slots`, so a slot can name a package the day's `apps` does not have. Not every day carries `slots`: today and yesterday always do, older days only when their slots were not delivered before. How to store a day is in [behaviour.md](behaviour.md#screen-time).

## Test ping and heartbeat

A test ping proves that the URL and the secret work. It is described in [transport.md](transport.md#test-ping): `"test": true`, `message`, `timestamp`, `app_version`, `source` and `writeback`, and nothing to store.

A heartbeat is a health payload that carries a `writeback` block and nothing else to act on: no record arrays, no `daily_totals`, no `activity_rings`, no `deleted_records`, no `deletions_unavailable` and no `records_outside_window`. That is the one definition, the same as in [Terms](README.md#terms), and R6 refers to it.

Today it is the request an Android phone with Receive switched on makes to the Receive address of the [signed answer](answers.md) when a sync has nothing to send, and to ask for more readings:

```json
{
  "timestamp": "2026-12-01T12:00:00Z",
  "app_version": "1.36.0",
  "source": "health_connect",
  "writeback": { "protocol": 1, "types": ["weight"], "history": false, "answer": "body", "ack": [], "failed": [] }
}
```

The app's heartbeat has only these four keys: no `sequence` and no `timezone`. Android sends it only to the Receive address ([answers.md](answers.md#what-the-app-asks-for)), which it picks by the shape of the URL, so a receiver at such an address gets heartbeats whether or not it implements answers. A receiver stores nothing from a heartbeat (R6) and ignores `writeback` wherever it appears unless it implements answers.

A `writeback` block does not make a payload a heartbeat. Every health payload to the Receive address carries one, a deletion payload too:

```json
{
  "timestamp": "2026-12-01T12:05:00Z",
  "timezone": "Europe/Amsterdam",
  "app_version": "1.36.0",
  "source": "health_connect",
  "sequence": 1844,
  "deleted_records": [ { "type": "nutrition", "uuid": "abde87cd-1097-47ca-a262-0fdfe0a0b795" } ],
  "writeback": { "protocol": 1, "types": ["weight"], "history": false, "answer": "body", "ack": [], "failed": [] }
}
```

That is a deletion payload: a receiver applies its deletions (R8). A receiver that tells a heartbeat by its `writeback` block alone loses them.

## Diagnostics

Android only. A health payload with records, and the payload of an empty backfill window, carries `_diagnostics`: per payload key, what Health Connect returned for the types this payload read. It is there to explain a payload that holds less than expected. Its keys also say which types a backfill window read, which a receiver that reconciles deletions needs ([behaviour.md](behaviour.md#backfill)). Otherwise a receiver MAY ignore it; its contents are not covered by the version.

| Field | Meaning |
|---|---|
| `permission_granted` | Whether the app may read the type |
| `page_count`, `raw_record_count` | Pages and records Health Connect returned for the range that was read |
| `raw_min_time`, `raw_max_time` | The time range of those records |
| `raw_latest_modified_time` | The newest modification among them |
| `filtered_record_count` | Records that are in this payload |
| `min_time`, `max_time` | The time range of the records in this payload |
| `last_sync` | The moment this read filtered against: records changed after it are sent |
| `read_from` | Where the range that was read starts |
| `lookback_gap_from` | Null, unless the phone did not sync for so long that records between this moment and `read_from` were not read |
| `own_records_skipped` | Records the app wrote itself from a [signed answer](answers.md), left out of the payload |
| `error` | Why the type was not read or only in part, or null |

The times in `_diagnostics` can be `null`.
