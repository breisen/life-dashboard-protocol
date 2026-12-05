# Exercise types

What the `type` and `name` of an [`exercise`](payload.md#exercise) record hold, and of a `planned_exercise`: the one canonical name every activity has, and the values each sender puts on the wire for it.

The table under [Canonical names](#canonical-names) is normative: S19 and [Conformance](README.md#conformance) refer to it. The rest of this page is informative: it lists what the apps send at the versions in [spec/README.md](README.md#specification-and-app-versions).

## Contents

- [Canonical names](#canonical-names)
- [Reading the canonical name](#reading-the-canonical-name)
- [Android](#android)
- [iOS](#ios)
- [Another sender](#another-sender)
- [A value of your own](#a-value-of-your-own)
- [Counts toward](#counts-toward)
- [Stairs](#stairs)
- [What 1.3.0 had differently](#what-130-had-differently)

## Canonical names

Every activity has one canonical name, and a canonical name has one meaning, whichever sender reports it.

- **The meaning** of a name is that of the platform constant in its row: Health Connect's [exercise type constant](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord) (`ExerciseSessionRecord.EXERCISE_TYPE_*`) where the row has a value from `health_connect`, and HealthKit's [workout activity type](https://developer.apple.com/documentation/healthkit/hkworkoutactivitytype) (`HKWorkoutActivityType`) where it has a value from `healthkit_ios` only. Where a row has both, the two platforms name the same activity.
- **The name** is Health Connect's name for the constant in lower case where Health Connect has the activity, and HealthKit's name in snake_case where it does not.
- **The two middle columns** are what the Life Dashboard apps put in `type` for that activity. A `-` means that platform has no value for exactly that activity.
- **Counts toward** names the broader canonical name an activity is a kind of: `hand_cycling` is a kind of `biking`, and `running_treadmill` a kind of `running`. A sender sends the most specific name that fits. A receiver that wants fewer groups adds such a row to the name in that column. It is one step: a name that stands in that column has no entry there itself. [Counts toward](#counts-toward) says where each entry comes from.
- A later minor version can add rows. No version changes the meaning of a row, the name a row counts toward, or takes a row away. A name a receiver does not know is an unknown [kind](README.md#terms) (R4, R24).
- This table is the draft of the next version. It corrects the table of 1.3.0 in three places, listed under [What 1.3.0 had differently](#what-130-had-differently), and is final from the release that follows.

| Canonical name | `type` from `health_connect` | `type` from `healthkit_ios` | Counts toward |
|---|---|---|---|
| `archery` | - | `archery` |  |
| `badminton` | `"2"` | `badminton` |  |
| `barre` | - | `barre` |  |
| `baseball` | `"4"` | `baseball` |  |
| `basketball` | `"5"` | `basketball` |  |
| `biking` | `"8"` | `cycling` |  |
| `biking_stationary` | `"9"` | - | `biking` |
| `boot_camp` | `"10"` | - |  |
| `bowling` | - | `bowling` |  |
| `boxing` | `"11"` | `boxing` | `martial_arts` |
| `calisthenics` | `"13"` | - |  |
| `cardio_dance` | - | `cardio_dance` | `dancing` |
| `cooldown` | - | `cooldown` |  |
| `core_training` | - | `core_training` |  |
| `cricket` | `"14"` | `cricket` |  |
| `cross_country_skiing` | - | `cross_country_skiing` | `skiing` |
| `cross_training` | - | `cross_training` |  |
| `curling` | - | `curling` |  |
| `dance_inspired_training` | - | `dance_inspired_training` |  |
| `dancing` | `"16"` | `dance` |  |
| `downhill_skiing` | - | `downhill_skiing` | `skiing` |
| `elliptical` | `"25"` | `elliptical` |  |
| `equestrian_sports` | - | `equestrian_sports` |  |
| `exercise_class` | `"26"` | - |  |
| `fencing` | `"27"` | `fencing` |  |
| `fishing` | - | `fishing` |  |
| `fitness_gaming` | - | `fitness_gaming` |  |
| `football_american` | `"28"` | `american_football` |  |
| `football_australian` | `"29"` | `australian_football` |  |
| `frisbee_disc` | `"31"` | `disc_sports` |  |
| `functional_strength_training` | - | `functional_strength_training` | `strength_training` |
| `golf` | `"32"` | `golf` |  |
| `guided_breathing` | `"33"` | - |  |
| `gymnastics` | `"34"` | `gymnastics` |  |
| `hand_cycling` | - | `hand_cycling` | `biking` |
| `handball` | `"35"` | `handball` |  |
| `high_intensity_interval_training` | `"36"` | `hiit` |  |
| `hiking` | `"37"` | `hiking` |  |
| `hockey` | - | `hockey` |  |
| `hunting` | - | `hunting` |  |
| `ice_hockey` | `"38"` | - | `hockey` |
| `ice_skating` | `"39"` | - | `skating` |
| `jump_rope` | - | `jump_rope` |  |
| `kickboxing` | - | `kickboxing` | `martial_arts` |
| `lacrosse` | - | `lacrosse` |  |
| `martial_arts` | `"44"` | `martial_arts` |  |
| `mind_and_body` | - | `mind_and_body` |  |
| `mixed_cardio` | - | `mixed_cardio` |  |
| `mixed_metabolic_cardio_training` | - | `mixed_metabolic_cardio_training` |  |
| `other_workout` | `"0"` | `other` |  |
| `paddling` | `"46"` | `paddle_sports` |  |
| `paragliding` | `"47"` | - |  |
| `pickleball` | - | `pickleball` |  |
| `pilates` | `"48"` | `pilates` |  |
| `play` | - | `play` |  |
| `preparation_and_recovery` | - | `preparation_and_recovery` |  |
| `racquetball` | `"50"` | `racquetball` |  |
| `rock_climbing` | `"51"` | `climbing` |  |
| `roller_hockey` | `"52"` | - | `hockey` |
| `rowing` | `"53"` | `rowing` |  |
| `rowing_machine` | `"54"` | - | `rowing` |
| `rugby` | `"55"` | `rugby` |  |
| `running` | `"56"` | `running` |  |
| `running_treadmill` | `"57"` | - | `running` |
| `sailing` | `"58"` | `sailing` |  |
| `scuba_diving` | `"59"` | `underwater_diving` |  |
| `skating` | `"60"` | `skating_sports` |  |
| `skiing` | `"61"` | - |  |
| `snow_sports` | - | `snow_sports` |  |
| `snowboarding` | `"62"` | `snowboarding` |  |
| `snowshoeing` | `"63"` | - |  |
| `soccer` | `"64"` | `soccer` |  |
| `social_dance` | - | `social_dance` | `dancing` |
| `softball` | `"65"` | `softball` |  |
| `squash` | `"66"` | `squash` |  |
| `stair_climbing` | `"68"` | `stairs` |  |
| `stair_climbing_machine` | `"69"` | `stair_climbing` | `stair_climbing` |
| `step_training` | - | `step_training` |  |
| `strength_training` | `"70"` | - |  |
| `stretching` | `"71"` | `flexibility` |  |
| `surfing` | `"72"` | `surfing_sports` |  |
| `swim_bike_run` | - | `swim_bike_run` |  |
| `swimming` | - | `swimming` |  |
| `swimming_open_water` | `"73"` | - | `swimming` |
| `swimming_pool` | `"74"` | - | `swimming` |
| `table_tennis` | `"75"` | `table_tennis` |  |
| `tai_chi` | - | `tai_chi` | `martial_arts` |
| `tennis` | `"76"` | `tennis` |  |
| `track_and_field` | - | `track_and_field` |  |
| `traditional_strength_training` | - | `traditional_strength_training` | `strength_training` |
| `transition` | - | `transition` |  |
| `volleyball` | `"78"` | `volleyball` |  |
| `walking` | `"79"` | `walking` |  |
| `water_fitness` | - | `water_fitness` |  |
| `water_polo` | `"80"` | `water_polo` |  |
| `water_sports` | - | `water_sports` |  |
| `weightlifting` | `"81"` | - | `strength_training` |
| `wheelchair` | `"82"` | - |  |
| `wheelchair_run_pace` | - | `wheelchair_run_pace` | `wheelchair` |
| `wheelchair_walk_pace` | - | `wheelchair_walk_pace` | `wheelchair` |
| `wrestling` | - | `wrestling` | `martial_arts` |
| `yoga` | `"83"` | `yoga` |  |
These are 102 names: 43 with a value on both platforms, 18 that only Health Connect has and 41 that only HealthKit has.

## Reading the canonical name

From an `exercise` or a `planned_exercise` record, with the `source` of its payload:

1. **`name` is there.** It is the canonical name. Android sends it, and another sender may.
2. **No `name`, and `source` is `healthkit_ios`.** `type` is HealthKit's name. It is the canonical name, except for the 15 values in the table under [iOS](#ios).
3. **No `name`, and `source` is `health_connect`.** The app did not know the constant, or it is older than 1.27.0. Look `type` up in the `health_connect` column above.
4. **No `name`, and any other `source`.** `type` is the canonical name (S19).

A value that is not in the table after these steps is an unknown kind: keep the record (R24) and do not reject the payload for it (R4).

Some activities do not line up between the platforms, and stay names of their own:

- `swimming` from an iPhone does not say pool or open water. Android has `swimming_pool` and `swimming_open_water` and no plain `swimming`.
- `hockey` from an iPhone is any hockey, on ice, on a field or on wheels. Android has `ice_hockey` and `roller_hockey` and no plain `hockey`.
- Android's `skiing`, `strength_training` and `wheelchair` have no single counterpart on an iPhone, which sends a narrower name: `downhill_skiing` or `cross_country_skiing`, `functional_strength_training` or `traditional_strength_training`, `wheelchair_walk_pace` or `wheelchair_run_pace`.
- Android has a name for a workout on a machine or indoors where an iPhone has one name for both: `running_treadmill`, `biking_stationary`, `rowing_machine`.
- `calisthenics` (Android) and `core_training` (iPhone) are two activities. Exercises with the body's own weight train more than the core, and core training is not always done without weights. Neither platform has the other's type.
- `stair_climbing` is the one string that both apps send with another meaning, see [Stairs](#stairs).

The last column of the table joins the narrower names to the broader one, see [Counts toward](#counts-toward).

## Android

`type` is Health Connect's exercise type constant as a string of digits, and `name` is the canonical name of that constant:

```json
"exercise": [
  { "type": "56", "name": "running", "start_time": "2026-12-01T07:00:00Z", "end_time": "2026-12-01T08:00:00Z", "duration_seconds": 3600 }
]
```

The app knows the 61 constants in the `health_connect` column; numbers in between are not exercise types it names. A constant it does not know, from a newer Health Connect, goes out with its `type` and without `name`.

The `type` of a segment in `segments` and of a step in `planned_exercise` is another list, Health Connect's exercise segment constants (`ExerciseSegment.EXERCISE_SEGMENT_TYPE_*`) as digits. It has no `name`, and this page does not cover it.

## iOS

`type` is HealthKit's workout activity type in snake_case, and there is no `name`:

```json
"exercise": [
  { "type": "running", "start_time": "2026-12-01T07:00:00Z", "end_time": "2026-12-01T08:00:00Z", "duration_seconds": 3600 }
]
```

The app sends 84 values, all in the `healthkit_ios` column above. For 69 of them the value is the canonical name. For these 15 it is not, because Health Connect has the same activity under another name:

| `type` from `healthkit_ios` | Canonical name |
|---|---|
| `american_football` | `football_american` |
| `australian_football` | `football_australian` |
| `climbing` | `rock_climbing` |
| `cycling` | `biking` |
| `dance` | `dancing` |
| `disc_sports` | `frisbee_disc` |
| `flexibility` | `stretching` |
| `hiit` | `high_intensity_interval_training` |
| `other` | `other_workout` |
| `paddle_sports` | `paddling` |
| `skating_sports` | `skating` |
| `stair_climbing` | `stair_climbing_machine` |
| `stairs` | `stair_climbing` |
| `surfing_sports` | `surfing` |
| `underwater_diving` | `scuba_diving` |

- A workout of an activity type from a later iOS than the app was built with goes out as `other`.
- High intensity interval training is `hiit`, kept as it was first sent.
- The three activity types that HealthKit has deprecated, `dance`, `dance_inspired_training` and `mixed_metabolic_cardio_training`, are still sent for workouts that were saved under them.

Both apps send their platform's own value, and that does not change: a receiver that reads an iPhone's `type` keeps working. The table is what gives each value its one meaning.

## Another sender

A sender with a `source` of its own sends the canonical name as `type` (S19):

```json
"exercise": [
  { "type": "running", "start_time": "2026-12-01T07:00:00Z", "end_time": "2026-12-01T08:00:00Z", "duration_seconds": 3600, "uuid": "9a1d3c52-0b7e-4f5a-8c61-2e4f6a8b0c1d" }
]
```

- It sends the most specific name that fits: `hand_cycling` and not `biking` when it knows which.
- When no name fits it sends `other_workout`.
- It MAY send `name` as well, with the same value as `type`.
- It does not send a string of digits: those are Health Connect's numbers, and they have that meaning only from `health_connect`.
- It does not send an iPhone value that is not a canonical name, such as `cycling` or `hiit`: those have their meaning only from `healthkit_ios`. `stair_climbing` from another sender is real stairs, as the canonical table says, and a machine is `stair_climbing_machine`.

The `type` of a segment or of a planned step is Health Connect's segment constant as digits from every sender; S19 is about the `type` of the record itself.

An activity that is missing from the table can be proposed with the form [Propose a field or record type](https://github.com/owen282000/life-dashboard-protocol/issues/new?template=proposal.yml). It enters the table in a minor version.

## A value of your own

A sender that knows more than a canonical name says MAY add a key of its own to the record (S19). The key starts with a name the sender controls, as its `source` does (S16), followed by a dot and a word:

```json
"exercise": [
  { "type": "rock_climbing", "com.example.healthapp.activity": "bouldering", "start_time": "2026-12-01T17:00:00Z", "end_time": "2026-12-01T18:00:00Z", "duration_seconds": 3600, "uuid": "c2e4a6b8-1d3f-4a5c-9e7b-0f2d4c6e8a1b" }
]
```

The keys of this specification are lower case letters, digits and underscores, and never hold a dot, so a key with one cannot collide with a later version. A receiver that does not know the key ignores it (R4). `type` still carries a canonical name, so every receiver can place the record.

## Counts toward

The last column of the table says which broader name an activity is a kind of. A receiver that shows every type ignores it. A receiver that wants one line for running adds `running_treadmill` to `running`, and so on down the column. Without it, the same run would land in two groups depending on the phone: an iPhone has one type for a run outdoors and on a treadmill, and Android has two.

An entry is there for one of these reasons, and for no other:

| Rows | Counts toward | Why |
|---|---|---|
| `biking_stationary`, `rowing_machine`, `running_treadmill`, `stair_climbing_machine` | `biking`, `rowing`, `running`, `stair_climbing` | The same activity on a machine or indoors. Health Connect has a constant for each next to the plain one; HealthKit has one type for both, except for stairs |
| `swimming_open_water`, `swimming_pool` | `swimming` | Health Connect names where; HealthKit's `swimming` does not |
| `ice_hockey`, `roller_hockey` | `hockey` | Apple documents [`hockey`](https://developer.apple.com/documentation/healthkit/hkworkoutactivitytype/hockey) as "playing hockey, including ice hockey, field hockey, and related sports" |
| `ice_skating` | `skating` | Apple documents [`skatingSports`](https://developer.apple.com/documentation/healthkit/hkworkoutactivitytype/skatingsports), which is `skating` here, as "skating activities, including ice skating, speed skating, inline skating, and skateboarding" |
| `weightlifting`, `functional_strength_training`, `traditional_strength_training` | `strength_training` | Lifting weights is strength training, and Apple documents its two types as "strength training, primarily with free weights and body weight" and "strength training exercises primarily using machines or free weights" |
| `cross_country_skiing`, `downhill_skiing` | `skiing` | Two kinds of skiing; Health Connect has the one name |
| `hand_cycling` | `biking` | Cycling with the arms |
| `wheelchair_run_pace`, `wheelchair_walk_pace` | `wheelchair` | Health Connect has one wheelchair type; HealthKit splits it by pace |
| `cardio_dance`, `social_dance` | `dancing` | Apple documents them as "cardiovascular dance workouts" and "dancing with a partner or partners, such as swing, salsa, or folk dances" |
| `boxing`, `kickboxing`, `tai_chi`, `wrestling` | `martial_arts` | Apple's page lists these four with `martialArts` under the heading Martial arts |

Three rows that look like candidates have no entry, on purpose:

- **`dance_inspired_training` does not count toward `dancing`.** Apple documents [`danceInspiredTraining`](https://developer.apple.com/documentation/healthkit/hkworkoutactivitytype/danceinspiredtraining) as "workouts inspired by dance, including Pilates, Barre, and Feldenkrais". A pilates class saved under it is not a dance, and nothing in the record says which of the three it was.
- **`calisthenics` and `core_training` count toward nothing**, and not toward each other. Neither platform documents them as a kind of strength training.
- **`mixed_metabolic_cardio_training` does not count toward `mixed_cardio`.** Apple documents the first as "any mix of cardio-focused exercises" and the second as "workouts that mix a variety of cardio exercise machines or modalities", and does not say that one is the other.

Health Connect's page lists its constants by name and number, without a description, so where the two platforms have to be compared, Apple's description decides. The comparison was made on 5 December 2026.

## Stairs

The string `stair_climbing` comes from both apps and means the opposite thing from each:

| Activity | Canonical name | Android `type`, `name` | iOS `type` |
|---|---|---|---|
| Real stairs: in a stairwell, a stadium | `stair_climbing` | `"68"`, `stair_climbing` | `stairs` |
| A stair climbing machine | `stair_climbing_machine` | `"69"`, `stair_climbing_machine` | `stair_climbing` |

Apple documents [`HKWorkoutActivityType.stairClimbing`](https://developer.apple.com/documentation/healthkit/hkworkoutactivitytype/stairclimbing), which the iOS app sends as `stair_climbing`, as "workouts using a stair climbing machine", and [`stairs`](https://developer.apple.com/documentation/healthkit/hkworkoutactivitytype/stairs) as "running, walking, or other drills using stairs (for example, in a stadium or inside a multilevel building)". Health Connect has [`EXERCISE_TYPE_STAIR_CLIMBING`](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord) (68) next to `EXERCISE_TYPE_STAIR_CLIMBING_MACHINE` (69), so its plain `stair_climbing` is the one without a machine.

A receiver that takes an iPhone's `type` for a canonical name puts its machine workouts with an Android phone's stairwell workouts. Read it with the payload's `source`, as [Reading the canonical name](#reading-the-canonical-name) says: `stair_climbing` from `healthkit_ios` is `stair_climbing_machine`, and `stairs` is `stair_climbing`. Versions 1.0 and 1.1 of this page had the two the other way round, and so does the Home Assistant integration up to 1.9.0.

## What 1.3.0 had differently

Version 1.3.0 was the first with this table. The draft of the next version corrects it in three places, before the table is final:

| In 1.3.0 | Now | Why |
|---|---|---|
| An iPhone's `core_training` read as `calisthenics`, in one row | `core_training` is a canonical name of its own, and `calisthenics` has no value from an iPhone | They are two activities, and neither platform says they are one |
| `dance_inspired_training` counted toward `dancing` | It counts toward nothing | Apple puts pilates and barre under it |
| No entry under Counts toward for `biking_stationary`, `boxing`, `ice_hockey`, `ice_skating`, `roller_hockey`, `rowing_machine`, `running_treadmill`, `stair_climbing_machine`, `swimming_open_water`, `swimming_pool`, `tai_chi` and `weightlifting` | Each counts toward the name in the table | The column was filled in for the names an iPhone sends and left empty for the ones Android sends |

What this means for a receiver that read 1.3.0: an iPhone's core training was filed under `calisthenics`, and is `core_training` from here on. Nothing an app sends changes. S19 binds only a sender with a `source` of its own, and none is known that sent a name under the old table.
