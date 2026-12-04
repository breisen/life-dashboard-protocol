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

An iPhone sends the same shape with `"source": "healthkit_ios"` and without `_diagnostics`.

## Kinds of request

A request is one of these. The table is for reading a body; a receiver does not have to tell them apart. It stores nothing when `test` is `true` or the body is a heartbeat (R6), and otherwise applies whatever the payload carries.

| Kind | How to recognise it | Store it? |
|---|---|---|
| Test ping | `"test": true` | No |
| Screen Time payload | `"source": "screen_time"` | Yes, see [Screen Time payload](#screen-time-payload) |
| Backfill payload | `"backfill": true` | Yes, like a sync payload, see [Backfill fields](#backfill-fields). The payload of an empty window has no record arrays |
| Sync payload | `source` is `health_connect` or `healthkit_ios`, with record arrays | Yes |
| Deletion payload | The same `source`, with `deleted_records`, `deletions_unavailable` or `records_outside_window` and no record arrays | Apply the deletions |
| Heartbeat | Only `timestamp`, `app_version`, `source` and `writeback` (Android) | No, see [Test ping and heartbeat](#test-ping-and-heartbeat) |

## Top-level fields

| Field | Type | Present |
|---|---|---|
| `timestamp` | date-time | Always: when the payload was built |
| `app_version` | string | Always, except on a test ping from Android before 1.22.0: the sending app's version, such as `"1.36.0"` |
| `source` | string | Always: `health_connect` (Android, health data), `healthkit_ios` (iOS, health data) or `screen_time` (Android, screen time) |
| `timezone` | string | Sync, deletion, backfill and Screen Time payloads: the phone's IANA time zone when the payload was built, such as `"Europe/Amsterdam"` |
| `sequence` | integer | Sync, deletion, backfill and Screen Time payloads: a counter per install that only goes up, see [behaviour.md](behaviour.md#sequence-and-ordering) |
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
| `protocol` | string | Never sent by 1.x apps. A body of a later major version carries it, such as `"2.0"`: see [A later major version](README.md#a-later-major-version) |

`timestamp` and `source` are the only fields every request has, and `app_version` every request of a current app. A top-level key a receiver does not know is ignored (R4).

## Conventions

**Absent, not empty.** A field without a value is left out. The apps do not send `null` for a missing value (the exception is inside `_diagnostics`) and do not send an empty record array. A missing field means unknown, never 0.

**Times.** Every time is an instant in UTC, in [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339) form with `Z`: `2026-12-01T06:12:00Z` (S5). Android can add a fraction of 3, 6 or 9 digits (`2026-12-01T08:41:17.203Z`); iOS sends whole seconds. Use a parser that accepts all of these. In JavaScript, `Date.parse` does. In Python before 3.11, replace a trailing `Z` with `+00:00` and cut the fraction to 6 digits before `datetime.fromisoformat`. The one time that is not written in UTC is `slots[].start` in a [Screen Time payload](#screen-time-payload), which carries the phone's offset.

On iOS, `duration_seconds` is computed from the exact times before they are cut to whole seconds, so it can differ by one second from `end_time` minus `start_time` as written.

- A record over a period has `start_time` and `end_time`.
- A record at one moment has `time`.
- A sleep session has `session_end_time` and `duration_seconds`. It started at `session_end_time` minus `duration_seconds`.

**Dates.** A `date` is a local day as `YYYY-MM-DD`. iOS cuts days in the phone's zone at the moment the payload was built, the zone named by `timezone`, also for the earlier days in the payload. Android asks Health Connect for local days, and Health Connect places each record by the UTC offset the record was written with; that is the zone of `timezone` unless the user travelled or a record came from a device in another zone. A record that crosses midnight counts in both days, in proportion, on both platforms, so a day's total is not the sum of the records whose `start_time` falls on that date. The exception is `screen_time[].date`, see [Screen Time payload](#screen-time-payload).

**Numbers.** A field listed as integer is a JSON integer. A field listed as number is a decimal. Android always writes it with a decimal point (`75.0`, `1840.0`), and very small or large values can come in exponent notation (`1.0E-4`). iOS rounds to a fixed number of decimals per field and drops trailing zeros, so `97.0` arrives as `97`. Read every number field as a float.

**Units.** Fixed per field and named in the tables below: meters, kilograms, kcal, liters, degrees Celsius, mmHg, mmol/L, percent from 0 to 100. The unit the user or the source app chose does not change them.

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
| `type` | string | Android: Health Connect's [exercise type constant](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord) as a string of digits, `"56"` for running. iOS: the HealthKit activity in snake_case, `"running"`. Every value is listed in [exercise-types.md](exercise-types.md) |
| `name` | string | Android: Health Connect's name for that constant in lower case, such as `"running"` or `"strength_training"`. Left out for a constant the app does not know |
| `title` | string | Android: what the user or the recording app called the session. Left out when there is none |
| `duration_seconds` | integer | `end_time` minus `start_time`, pauses included |
| `kcal` | number | Active energy of the session in kcal. Optional, never 0 |
| `meters` | number | Distance of the session in meters. Optional, never 0 |
| `segments` | array | Android: the exercises or sets inside the session, each with `type` (Health Connect's [segment constant](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSegment) as a string of digits), `start_time`, `end_time` and optional `repetitions`. Left out when the recording app wrote none |
| `laps` | array | Android: the laps, each with `start_time`, `end_time` and optional `meters`. Left out when there are none |

`kcal` and `meters` are left out when the session has no such figure, when the figure is 0, when the user does not send active calories or distance, and on Android when the app ran out of time to ask for them in that sync. Read a missing one as unknown: when a stored copy of the same `uuid` has the figure, keep it.

For one activity name across platforms, use `name` on Android and `type` on iOS, then map them with the table in [exercise-types.md](exercise-types.md).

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
| `heart_rate_variability` | `heart_rate_variability_millis` number, ms. RMSSD from Android, SDNN from iOS | instant | A, I |
| `blood_pressure` | `systolic` number, `diastolic` number, mmHg | instant | A, I |
| `blood_glucose` | `mmol_per_liter` number | instant | A, I |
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
| `screen_time[].slots` | array | The day's use per quarter of an hour, oldest first, only the quarters with use. `[]` means no use that day; a day without the key is not covered by this payload |
| `slots[].start` | date-time | Start of the quarter, written with the phone's UTC offset at that moment (`Z` when the phone is on UTC) |
| `slots[].minutes` | number | Foreground minutes in the quarter, one decimal, every app counted. At most `slot_minutes` |
| `slots[].apps` | array | The apps of the quarter, most used first: `package` and `minutes` (one decimal). No `name`: look it up in the day's `apps` |

Minutes are foreground time. The launcher and the system UI are left out. An app with a minute or less in a day is left out of that day's `apps` but still counted in `slots`, so a slot can name a package the day's `apps` does not have. Not every day carries `slots`: today and yesterday always do, older days only when their slots were not delivered before. How to store a day is in [behaviour.md](behaviour.md#screen-time).

## Test ping and heartbeat

A test ping proves that the URL and the secret work. It is described in [transport.md](transport.md#test-ping): `"test": true`, `message`, `timestamp`, `app_version`, `source` and `writeback`, and nothing to store.

A heartbeat is the request an Android phone with Receive switched on makes to the Receive address of the [signed answer](answers.md) when a sync has nothing to send, and to ask for more readings:

```json
{
  "timestamp": "2026-12-01T12:00:00Z",
  "app_version": "1.36.0",
  "source": "health_connect",
  "writeback": { "protocol": 1, "types": ["weight"], "history": false, "answer": "body", "ack": [], "failed": [] }
}
```

It has no records, no `sequence` and no `timezone`. Android sends it only to the Receive address ([answers.md](answers.md#what-the-app-asks-for)), which it picks by the shape of the URL, so a receiver at such an address gets heartbeats whether or not it implements answers. A receiver stores nothing from a heartbeat (R6) and ignores `writeback` wherever it appears unless it implements answers.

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
