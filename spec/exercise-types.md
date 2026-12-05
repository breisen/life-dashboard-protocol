# Exercise types

Every value of `type` and `name` that the apps send in an [`exercise`](payload.md#exercise) record, and in `planned_exercise`. This page is informative: it lists what the apps send at the versions in [spec/README.md](README.md#specification-and-app-versions). A later app version can send a value that is not listed here, which a receiver handles as an unknown kind (R4, R24).

## Contents

- [Android](#android)
- [iOS](#ios)
- [One activity across platforms](#one-activity-across-platforms)
- [Stairs](#stairs)

## Android

`type` is Health Connect's exercise type constant (`ExerciseSessionRecord.EXERCISE_TYPE_*`) as a string of digits. `name` is Health Connect's name for that constant in lower case. A constant the app does not know, from a newer Health Connect, goes out with its `type` and without `name`.

The last column names the iOS `type` values that mean the same activity, as the [Home Assistant integration](https://github.com/owen282000/life-dashboard-ha) maps them, with one correction for the two stair types, see [Stairs](#stairs). A `-` means iOS has no value for exactly that activity.

| `type` | `name` | iOS `type` for the same activity |
|---|---|---|
| `"0"` | `other_workout` | `other` |
| `"2"` | `badminton` | `badminton` |
| `"4"` | `baseball` | `baseball` |
| `"5"` | `basketball` | `basketball` |
| `"8"` | `biking` | `cycling`, `hand_cycling` |
| `"9"` | `biking_stationary` | - |
| `"10"` | `boot_camp` | - |
| `"11"` | `boxing` | `boxing` |
| `"13"` | `calisthenics` | `core_training` |
| `"14"` | `cricket` | `cricket` |
| `"16"` | `dancing` | `dance`, `dance_inspired_training`, `cardio_dance`, `social_dance` |
| `"25"` | `elliptical` | `elliptical` |
| `"26"` | `exercise_class` | - |
| `"27"` | `fencing` | `fencing` |
| `"28"` | `football_american` | `american_football` |
| `"29"` | `football_australian` | `australian_football` |
| `"31"` | `frisbee_disc` | `disc_sports` |
| `"32"` | `golf` | `golf` |
| `"33"` | `guided_breathing` | - |
| `"34"` | `gymnastics` | `gymnastics` |
| `"35"` | `handball` | `handball` |
| `"36"` | `high_intensity_interval_training` | `hiit` |
| `"37"` | `hiking` | `hiking` |
| `"38"` | `ice_hockey` | - |
| `"39"` | `ice_skating` | - |
| `"44"` | `martial_arts` | `kickboxing`, `martial_arts`, `wrestling` |
| `"46"` | `paddling` | `paddle_sports` |
| `"47"` | `paragliding` | - |
| `"48"` | `pilates` | `pilates` |
| `"50"` | `racquetball` | `racquetball` |
| `"51"` | `rock_climbing` | `climbing` |
| `"52"` | `roller_hockey` | - |
| `"53"` | `rowing` | `rowing` |
| `"54"` | `rowing_machine` | - |
| `"55"` | `rugby` | `rugby` |
| `"56"` | `running` | `running` |
| `"57"` | `running_treadmill` | - |
| `"58"` | `sailing` | `sailing` |
| `"59"` | `scuba_diving` | `underwater_diving` |
| `"60"` | `skating` | `skating_sports` |
| `"61"` | `skiing` | `cross_country_skiing`, `downhill_skiing` |
| `"62"` | `snowboarding` | `snowboarding` |
| `"63"` | `snowshoeing` | - |
| `"64"` | `soccer` | `soccer` |
| `"65"` | `softball` | `softball` |
| `"66"` | `squash` | `squash` |
| `"68"` | `stair_climbing` | `stairs` |
| `"69"` | `stair_climbing_machine` | `stair_climbing` |
| `"70"` | `strength_training` | `functional_strength_training`, `traditional_strength_training` |
| `"71"` | `stretching` | `flexibility` |
| `"72"` | `surfing` | `surfing_sports` |
| `"73"` | `swimming_open_water` | - |
| `"74"` | `swimming_pool` | - |
| `"75"` | `table_tennis` | `table_tennis` |
| `"76"` | `tennis` | `tennis` |
| `"78"` | `volleyball` | `volleyball` |
| `"79"` | `walking` | `walking` |
| `"80"` | `water_polo` | `water_polo` |
| `"81"` | `weightlifting` | - |
| `"82"` | `wheelchair` | `wheelchair_run_pace`, `wheelchair_walk_pace` |
| `"83"` | `yoga` | `yoga` |


These 61 constants are the ones the app knows; numbers in between are not exercise types the app names.

The `type` of a segment in `segments` and of a step in `planned_exercise` is another list, Health Connect's exercise segment constants (`ExerciseSegment.EXERCISE_SEGMENT_TYPE_*`), and has no `name`.

## iOS

`type` is HealthKit's workout activity type (`HKWorkoutActivityType`) in snake_case. There is no `name`. A workout of an activity type from a later iOS than the app was built with goes out as `other`.

The 84 values: `american_football`, `archery`, `australian_football`, `badminton`, `barre`, `baseball`, `basketball`, `bowling`, `boxing`, `cardio_dance`, `climbing`, `cooldown`, `core_training`, `cricket`, `cross_country_skiing`, `cross_training`, `curling`, `cycling`, `dance`, `dance_inspired_training`, `disc_sports`, `downhill_skiing`, `elliptical`, `equestrian_sports`, `fencing`, `fishing`, `fitness_gaming`, `flexibility`, `functional_strength_training`, `golf`, `gymnastics`, `hand_cycling`, `handball`, `hiit`, `hiking`, `hockey`, `hunting`, `jump_rope`, `kickboxing`, `lacrosse`, `martial_arts`, `mind_and_body`, `mixed_cardio`, `mixed_metabolic_cardio_training`, `other`, `paddle_sports`, `pickleball`, `pilates`, `play`, `preparation_and_recovery`, `racquetball`, `rowing`, `rugby`, `running`, `sailing`, `skating_sports`, `snow_sports`, `snowboarding`, `soccer`, `social_dance`, `softball`, `squash`, `stair_climbing`, `stairs`, `step_training`, `surfing_sports`, `swim_bike_run`, `swimming`, `table_tennis`, `tai_chi`, `tennis`, `track_and_field`, `traditional_strength_training`, `transition`, `underwater_diving`, `volleyball`, `walking`, `water_fitness`, `water_polo`, `water_sports`, `wheelchair_run_pace`, `wheelchair_walk_pace`, `wrestling`, `yoga`.

High intensity interval training is `hiit`, kept as it was first sent. Activity types that HealthKit has deprecated, such as `dance`, `dance_inspired_training` and `mixed_metabolic_cardio_training`, are still sent for workouts that were saved under them.

The iOS values without an Android counterpart in the table above: `archery`, `barre`, `bowling`, `cooldown`, `cross_training`, `curling`, `equestrian_sports`, `fishing`, `fitness_gaming`, `hockey`, `hunting`, `jump_rope`, `lacrosse`, `mind_and_body`, `mixed_cardio`, `mixed_metabolic_cardio_training`, `pickleball`, `play`, `preparation_and_recovery`, `snow_sports`, `step_training`, `swim_bike_run`, `swimming`, `tai_chi`, `track_and_field`, `transition`, `water_fitness`, `water_sports`.

## One activity across platforms

For one activity name across platforms, use `name` on Android and `type` on iOS, then map them with the table under [Android](#android). Where a value has no counterpart, keep it as its own activity or count it as other:

- `swimming` on iOS does not say pool or open water. It is `"74"` (`swimming_pool`) or `"73"` (`swimming_open_water`) on Android; the integration keeps it as a key of its own.
- Several iOS values map to one Android value: `downhill_skiing` and `cross_country_skiing` are both `skiing`, the four kinds of dance are all `dancing`, both wheelchair paces are `wheelchair`.
- The Android value `high_intensity_interval_training` is `hiit` on iOS. Android's `name` for constants 28 and 29 is `football_american` and `football_australian`; iOS sends `american_football` and `australian_football`.
- `stair_climbing` is not the same activity on the two platforms, see below.

## Stairs

The name `stair_climbing` comes from both platforms and means the opposite thing on each:

| Activity | Android `type`, `name` | iOS `type` |
|---|---|---|
| Real stairs: in a stairwell, a stadium | `"68"`, `stair_climbing` | `stairs` |
| A stair climbing machine | `"69"`, `stair_climbing_machine` | `stair_climbing` |

Apple documents [`HKWorkoutActivityType.stairClimbing`](https://developer.apple.com/documentation/healthkit/hkworkoutactivitytype/stairclimbing), which the iOS app sends as `stair_climbing`, as "workouts using a stair climbing machine", and [`stairs`](https://developer.apple.com/documentation/healthkit/hkworkoutactivitytype/stairs) as "running, walking, or other drills using stairs (for example, in a stadium or inside a multilevel building)". Health Connect has [`EXERCISE_TYPE_STAIR_CLIMBING`](https://developer.android.com/reference/kotlin/androidx/health/connect/client/records/ExerciseSessionRecord) (68) next to `EXERCISE_TYPE_STAIR_CLIMBING_MACHINE` (69), so its plain `stair_climbing` is the one without a machine.

Both apps send the platform's own name unchanged, and that does not change. A receiver that maps by name alone puts an iPhone's machine workouts with an Android phone's stairwell workouts: map iOS `stair_climbing` to Android `stair_climbing_machine`, and iOS `stairs` to Android `stair_climbing`. Versions 1.0 and 1.1 of this page had the two the other way round, and so does the Home Assistant integration up to 1.9.0.
