# Platforms

Two apps send this protocol today: the Android app reads Health Connect and the phone's usage statistics, the iOS app reads Apple Health. They send the same envelope, the same keys and the same signature, so one receiver takes both. This page lists where they differ. A sender that is not one of the two has a `source` of its own and is neither column here: what it sends is in [payload.md](payload.md#the-source-field).

## Contents

- [At a glance](#at-a-glance)
- [Record types per platform](#record-types-per-platform)
- [Same key, different content](#same-key-different-content)
- [Records iOS builds itself](#records-ios-builds-itself)
- [Deletions on iOS](#deletions-on-ios)
- [Buckets](#buckets)
- [Delivery](#delivery)
- [Older app versions](#older-app-versions)

## At a glance

| | Android | iOS |
|---|---|---|
| `source` | `health_connect`, `screen_time` | `healthkit_ios` |
| Reads from | Health Connect, usage statistics | Apple Health (HealthKit) |
| Record keys | 41 | 41 (40 on iOS 17) |
| Screen Time payload | Yes | No |
| `daily_totals` | Yes | Yes |
| `deleted_records`, `deletions_unavailable` | Yes | Yes |
| `records_outside_window` | Yes | No |
| `_diagnostics` | Yes | No |
| Record `metadata` | When the user switched it on | No |
| Buckets, `_resolutions` | Yes | Yes |
| Backfill | Yes | Yes, `window_complete` always `false` |
| Test ping | Yes | Yes |
| `writeback` on sync payloads, heartbeats | Yes, to a receiver that [answers](answers.md) | No: only the test ping carries `writeback` |
| `uuid` | Health Connect record id, lower case; `<record id>#<epoch ms>` for per-sample types | HealthKit sample UUID, upper case |
| Record `source` | Package name: `com.fitbit.FitbitMobile` | The name Apple Health shows for the app or device: `Apple Watch`, often with the owner's name in it. Not a stable id: it changes when the user renames the device |
| Timestamps | With or without a fraction of 3, 6 or 9 digits | Whole seconds |
| Numbers | Always a decimal point: `97.0` | Rounded per field, trailing zeros dropped: `97` |
| `Content-Type` | `application/json; charset=utf-8` | `application/json` |

## Record types per platform

Both apps, 30 keys: `steps`, `distance`, `active_calories`, `total_calories`, `floors_climbed`, `exercise`, `weight`, `height`, `body_fat`, `lean_body_mass`, `body_temperature`, `basal_body_temperature`, `heart_rate`, `resting_heart_rate`, `heart_rate_variability`, `blood_pressure`, `blood_glucose`, `oxygen_saturation`, `respiratory_rate`, `vo2_max`, `sleep`, `hydration`, `nutrition`, `mindfulness`, `menstruation_period`, `menstruation_flow`, `intermenstrual_bleeding`, `ovulation_test`, `cervical_mucus`, `sexual_activity`.

Android only, 11 keys:

| Key | Why iOS does not send it |
|---|---|
| `speed`, `power`, `cycling_pedaling_cadence`, `wheelchair_pushes` | Not read by the iOS app |
| `steps_cadence`, `bone_mass`, `body_water_mass` | Apple Health has no such type |
| `elevation_gained` | Apple Health counts flights, sent as `floors_climbed` |
| `planned_exercise` | Apple Health holds workouts that were done, not planned ones |
| `skin_temperature` | Apple Health stores the wrist temperature itself, sent as `sleeping_wrist_temperature`, not a change against a baseline |
| `basal_metabolic_rate` | Apple Health stores resting energy per interval, which is part of `total_calories` |

iOS only, 11 keys, because Health Connect has no record that means the same: `activity_rings`, `time_in_daylight`, `walking_speed`, `walking_step_length`, `walking_asymmetry`, `walking_double_support`, `walking_steadiness`, `sleeping_wrist_temperature`, `breathing_disturbances`, `body_mass_index`, `waist_circumference`. `breathing_disturbances` exists from iOS 18; `body_mass_index` and `waist_circumference` come with the iPhone app 1.16.0 (version 1.1 of this specification).

In `daily_totals`, `elevation_gained_meters` and `wheelchair_pushes` come from Android only and `time_in_daylight_minutes` from iOS only.

## Same key, different content

| Key | Android | iOS |
|---|---|---|
| `exercise.type` | Health Connect's constant as digits: `"56"`. The name is in `name`: `"running"` | A name: `"running"`, `"hiit"`, `"other"`. The names come from HealthKit. For 68 of the 84 it is the canonical name that Android sends in `name`; the other 16 are mapped in [exercise-types.md](exercise-types.md#ios) |
| `exercise` | Also `name`, `title`, `segments`, `laps` | None of those four |
| `exercise.kcal`, `exercise.meters` | What the app that wrote the session recorded between its start and end. A total of 0 is left out, and so is a figure the app ran out of time to ask for in that sync | HealthKit's own figures for the workout. A total of 0 is left out |
| `heart_rate_variability_millis` | RMSSD | SDNN. Not the same number, so not one series (R28). Neither app sends `method` yet; a receiver reads the method from `source`, see [payload.md](payload.md#heart-rate-variability) |
| `blood_glucose.relation_to_meal`, `blood_glucose.meal_type` | Not sent yet. Health Connect holds both | Not sent yet. Apple Health holds only before and after a meal, and no meal type |
| `blood_pressure.body_position`, `blood_pressure.measurement_location` | Not sent yet. Health Connect holds both | Not sent yet. Apple Health holds neither |
| `sleep.stages[].stage` | `unknown`, `awake`, `sleeping`, `out_of_bed`, `light`, `deep`, `rem`, `awake_in_bed` | `unknown`, `awake`, `sleeping`, `light`, `deep`, `rem`, `in_bed` |
| `sleep.stages[]` | No `uuid` or `source` | Each stage has the `uuid` and `source` of its sample |
| `sleep` | One Health Connect session. `stages` can be `[]` | Built from stage samples, see below |
| `total_calories` | Health Connect's total calories | Resting plus active energy records. In `daily_totals` only on days with resting energy, which an iPhone without a Watch usually lacks |
| `distance` | Health Connect's distance | Every kind of distance Apple Health has, in one key |
| `floors_climbed.floors` | A decimal | A whole number of flights |
| `nutrition` | 38 nutrient fields and `meal_type` | 34 nutrient fields: no `energy_from_fat_kcal`, `unsaturated_fat_g`, `trans_fat_g`, `folic_acid_mcg`, and no `meal_type` |
| `mindfulness` | `title` when the source wrote one | No `title` |
| `cervical_mucus.sensation` | As logged | Always `unknown` |
| `menstruation_period` | A Health Connect record | Derived from flow days, see below |

iOS rounds each number to a fixed number of decimals: 3 for `meters`, `liters` and `meters_per_second`; 2 for `kilograms`, `calories`, `kcal`, `celsius`, `mmol_per_liter`, the nutrient amounts, `move_kcal`, `move_goal_kcal`, the `count` of `breathing_disturbances` and the distance and calories in `daily_totals`; 1 for `percentage`, `systolic`, `diastolic`, `rate`, `heart_rate_variability_millis`, `vo2_ml_per_min_per_kg`, `kilograms_per_square_meter`, `minutes` and `time_in_daylight_minutes`. Android does not round, except `exercise.kcal` (2 decimals) and `exercise.meters` (3).

## Records iOS builds itself

Apple Health has no record for some things Health Connect has one for. The iOS app builds them, and derives their `uuid` from their first sample. It stays the same while a night or a period grows at its end, and changes in the cases [behaviour.md](behaviour.md#sleep) lists, so the same night can arrive under a second `uuid`:

- **Sleep sessions.** The sleep samples of every app and device are sorted by start and grouped into sessions: a sample that starts more than 1 hour after the end of the sample before it starts a new session, also when an `in_bed` sample spans the gap, so two sessions of one night can overlap. The session's `uuid` is derived from its earliest stage. Its `source` is the app or device with the most time in the session, not counting `in_bed` unless the session has nothing else. A night that was sent and then grew at its end comes again under the same `uuid`: replace it.
- **Menstruation periods.** Derived from consecutive flow days, where a gap of up to 48 hours bridges one missed day. The `uuid` comes from the first flow day. A period that grew at its end comes again under the same `uuid`. A sync looks back 14 days, so a longer period gets a new `uuid` for the part it sees.
- **Blood pressure.** One record per reading, with the `uuid` of its systolic sample. A value without its other half is not sent.
- **Nutrition.** One record per food, with the `uuid` of its energy sample, or else of its protein, carbohydrate or fat sample.
- **Activity rings.** One record per local day, without `uuid`.

## Deletions on iOS

The shape is the same: `deleted_records` with `type` and `uuid`. The differences:

- Every sample has its own `uuid`. Match it exactly; the `<record id>#` prefix rule is for Android.
- A sleep deletion names a stage, by `stages[].uuid`, not the session, and the session is not sent again because of it. Remove the stage from the session that holds it and recompute; drop the session when no stage is left. See [behaviour.md](behaviour.md#sleep).
- An active energy sample is part of `active_calories` and of `total_calories`, so its deletion is named under both.
- A blood pressure reading is named by its systolic sample, a food by the sample its `uuid` comes from. A deletion can therefore name a `uuid` no record carried. Ignore a `uuid` you do not have.
- `menstruation_period` and `activity_rings` never appear in `deleted_records`. A day of rings that changed is sent again. A period whose flow days were all deleted is not named: its flow days are.
- A deletion can arrive twice, but is not lost: it stays on the phone until a payload that carries it was delivered or queued.

## Buckets

Both apps send [buckets](payload.md#buckets) in the same shape and with the same merge rule. iOS can bucket eight series: `heart_rate`, `heart_rate_variability`, `oxygen_saturation`, `respiratory_rate` (averaged) and `steps`, `distance`, `active_calories`, `total_calories` (summed). Android can bucket those and `speed`, `power`, `cycling_pedaling_cadence`, `steps_cadence`, `skin_temperature` (averaged) and `floors_climbed`, `elevation_gained`, `wheelchair_pushes` (summed).

On iOS the `sources` of a bucket are names from Apple Health, and a backfill sends each bucket with the backfill window it starts in, so a bucket can end a few minutes after that payload's `window_end`.

## Delivery

The [transport](transport.md) is the same. The differences a receiver can notice:

| | Android | iOS |
|---|---|---|
| Plain `http://` | After the user switches it on, for every address, on every network | To an IP address (a public one too), a `.local` name or a name without a dot, on every network. Other names are refused by iOS |
| Server certificate | Trusted by the system's certificate authorities; ones the user installed are not trusted | Trusted by iOS, which includes a certificate authority profile the user installed and fully trusted |
| A payload refused with `400`, `413` or `422` | Offered again on every sync for a week, then dropped | Offered again once a day. Dropped once it is older than 7 days and a delivery of it fails again |
| A payload that fails with another status (`401`, `5xx`, ...) | Kept until it is delivered | Dropped once it is older than 7 days and the receiver answers it with a failure again. Kept while the receiver does not answer at all |
| Screen Time in the outbox | Only the newest failed payload is kept | Not applicable |
| The check after pairing | A test ping, retried like a sync | A test ping, one attempt |

## Older app versions

Version 1.0 describes Android 1.36.0 and iOS 1.15.0 and later. Phones that were not updated, and payloads that waited in an outbox, can still send what an older version built. `app_version` says which, except on a test ping from Android before 1.22.0. A receiver that does not rely on optional fields (R5) handles them. The cases worth knowing:

| Missing | Before |
|---|---|
| `uuid` and `source` on records | Android 1.6.0, iOS 1.1.0 |
| `uuid` on `sleep` | iOS 1.4.0 |
| `uuid` on `menstruation_period` | iOS 1.5.0 |
| `sequence` | Android 1.18.0 (Screen Time: 1.21.0), iOS 1.6.0 |
| `deleted_records`, `deletions_unavailable`, `window_complete` | Android 1.18.0 |
| `timezone` | Android 1.27.0, iOS 1.9.0 |
| `complete` on a bucket | Android 1.23.0, iOS 1.7.0. Combine such a bucket with the stored window |
| `metadata`, `app_filter`, `filtered_screen_time_minutes` | Android 1.23.0 |
| `exercise.name`, `exercise.title` | Android 1.27.0 |
| `exercise.segments`, `exercise.laps` | Android 1.26.0 |
| `exercise.kcal`, `exercise.meters` | Android 1.36.0, iOS 1.15.0 |
| `slots`, `slot_minutes` | Android 1.35.0 |
| `writeback` on a test ping | Android 1.32.0, iOS 1.13.0 |
| `method` on `heart_rate_variability`, `relation_to_meal` and `meal_type` on `blood_glucose`, `body_position` and `measurement_location` on `blood_pressure` | Every app version so far: version 1.2 of this specification describes them before an app sends them |
| `method` on a bucket of `heart_rate_variability` | Every app version so far: version 1.3 describes it before an app sends it |
| `app_version` on a test ping | Android 1.22.0. The schema requires `app_version`, so such a ping does not validate; a receiver stores nothing from a ping either way |

Android 1.18.0 through 1.21.0 could name a `uuid` in `deleted_records` and send it as a record in the same payload. Applying deletions before records, as [behaviour.md](behaviour.md#deletions) says, handles that.

The full history is in the changelogs of the [Android app](https://github.com/owen282000/life-dashboard-companion-app/blob/main/CHANGELOG.md) and the [iOS app](https://github.com/owen282000/life-dashboard-companion-app-ios/blob/main/CHANGELOG.md).
