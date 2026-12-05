# Behaviour

What the sender does over time, and what a receiver does with it: the same record arriving twice, payloads arriving late, deletions, sleep sessions, daily totals, buckets, backfills and Screen Time. The fields themselves are in [payload.md](payload.md). The requirements are numbered in [Conformance](README.md#conformance); this page explains them.

## Contents

- [Receiver algorithm](#receiver-algorithm)
- [One sender per address](#one-sender-per-address)
- [Records and uuid](#records-and-uuid)
- [Sequence and ordering](#sequence-and-ordering)
- [The outbox](#the-outbox)
- [Daily totals](#daily-totals)
- [Sleep](#sleep)
- [Deletions](#deletions)
- [Buckets](#buckets)
- [Backfill](#backfill)
- [Screen Time](#screen-time)

## Receiver algorithm

A receiver that stores records and days does this for every request. Steps 1 to 4 carry MUSTs of [Conformance](README.md#conformance); steps 5 and 6 are the SHOULDs R14, R17 to R19 and R34, with the MUSTs R25, R31, R38 and R40 that go with them, which the [vectors](../vectors/) expect as well.

1. Read the body with a size limit and a timeout. Verify `X-Signature` over the raw bytes (R1 to R3). The address the request came to says which phone it is from (R32).
2. Parse the body as strict JSON in UTF-8, at most 64 levels deep, and respond with `400` to a body that is not (R29, R39, [transport.md](transport.md#parsing-the-body)). Whatever the body holds, respond (R39). Read `"protocol": null` as no `protocol` (R30). When `protocol` is present and its major is not `1`, respond with `400` and stop (R11, R16).
3. When `"test": true`, or the body is a heartbeat, store nothing and respond with `2xx` (R6). A heartbeat has a `writeback` block and nothing to store; a payload with a `writeback` block and deletions goes on to step 4.
4. Apply `deleted_records` first, then the records, upserting on `uuid` per record type (R7, R8). Ignore what you do not know (R4).
5. Let `sequence` decide every conflict, with these rules:
   - Read `sequence` only when it is a whole number from 0 to 9007199254740991 (R31), and a time only by the one [grammar](payload.md#times) (R40). Anything else is missing.
   - Keep with every stored record, day and Screen Time day the `sequence` and the `timestamp` of the payload it came from (R38).
   - Keep every deletion as a tombstone: record type, `uuid`, `sequence`, and the `timestamp` of the payload that deleted the record (R18, R25).
   - A record or a day replaces the stored one unless the stored one came from a payload with a higher `sequence`. A payload without `sequence` applies (R31).
   - A payload of an earlier install is ordered by `timestamp` instead of `sequence`: it does not replace or delete what came from a payload with a later `timestamp` (R38).
   - A record whose `uuid` has a tombstone with a higher `sequence` stays deleted. Where the two cannot be compared by `sequence`, it stays deleted when the payload's `timestamp` is earlier than the tombstone's (R25). A deletion does not remove a stored copy that came from a payload with a higher `sequence`.
   - A payload that was applied before, the same bytes with the same `sequence`, is skipped as a whole. A payload with a lower `sequence` than one already applied is not (R31).
   - When a newer copy of an `exercise` leaves out `kcal` or `meters`, or a Screen Time day comes again without `slots`, keep the stored ones (R34).
   - Recognise a new install, and after it a payload of an earlier one, see [A new install](#a-new-install).
6. Respond with `2xx` within a few seconds (R14).

Sleep sessions, menstruation periods, `daily_totals` and buckets have rules of their own on top of this, below.

## One sender per address

The payload does not say which phone sent it. `sequence` counts per install of the app, and nothing in a health payload names that install. The only thing that says which phone a request is from is the address it arrives at. So a receiver that uses `sequence` MUST give each phone an address of its own (R32):

- a URL of its own, such as a path or a webhook id. The Home Assistant integration gives every phone its own webhook id. The receiver then knows the phone before it checks the signature.
- or, on a URL that phones share, a secret of its own. The receiver then tries each secret to find the phone.

Keep everything on this page per address: the applied `sequence` numbers, the `sequence` and `timestamp` of what is stored, the days, the tombstones, the stored windows and the start of the current install. Compare `sequence` only between payloads that arrived at one address: the number 40 of one phone says nothing about the number 900 of another, and a receiver that mixes them skips one phone's payloads as old and takes the other's for a new install.

A receiver where phones share one address, the same URL and the same secret, cannot tell their counters apart. It MUST NOT use `sequence` (R32): it keys records on `uuid`, lets the last arrival win, and SHOULD say in its documentation that it does, so that a user with two phones knows. The protocol has no field that names the phone, and does not add one: the address does that.

An address of its own does not separate people. Give every person their own secret: the signature does not cover the URL, so whoever holds a secret can sign for every address that accepts it (see [security.md](security.md#one-secret-per-person)).

`source` separates the two kinds of payload one Android phone sends, `health_connect` and `screen_time`, which share one counter. An Android phone, an iPhone and [another sender](payload.md#the-source-field) send the same record types, so one receiver can take all of them, each as a sender of its own. Keep `source` with what you store (R36): it is the only thing in a payload that says what kind of sender built it.

## Records and uuid

`uuid` is the id the platform gave the record, and it does not change (S3). The same record arrives again:

- after a delivery that failed or timed out, from [the outbox](#the-outbox)
- when the sender did not see the `2xx` and tries again
- in a [backfill](#backfill), which sends its whole range again
- on Android, when the source app edits the record: the same `uuid` with new content
- on iOS, when a sleep session or a menstruation period grew at its end: the same `uuid` with a later end

So an arriving record replaces the stored record with that `uuid` (R7). It is an upsert, not an insert and not "ignore if present". When two copies arrive out of order, the one from the payload with the higher `sequence` is the newer one, within one install; across installs it is the one from the payload with the later `timestamp` (R38).

On iOS an edit never arrives under the same `uuid`: Apple Health deletes the old sample and saves a new one, so the old `uuid` comes in `deleted_records` and the new one as a record. A receiver that skips `deleted_records` keeps both.

A `uuid` identifies one record of one source. Two apps that both recorded the same walk write two records with two `uuid`s, and both are sent. `uuid` does not collapse those. For steps, distance, calories and floors, use `daily_totals` for the day. `daily_totals` has no sleep, hydration, nutrition or exercise: for those, pick one `source` per night or day, or merge overlapping records yourself, as [Sleep](#sleep) describes for nights.

A newer copy is the whole record: a field it leaves out is gone, such as an exercise `title` the user removed. Two fields are the exception. `kcal` and `meters` of an `exercise` mean unknown when they are missing, not removed: on Android an `exercise` can go out without them when the app ran out of time to ask for them in that sync, and a later copy of the same `uuid` can lack a figure an earlier one had. A receiver SHOULD keep the stored figure in that case (R34): when the newer copy replaces the stored one, it takes over the stored `kcal` or `meters` it does not carry itself.

```json
{ "type": "56", "name": "running", "start_time": "2026-12-01T07:00:00Z", "end_time": "2026-12-01T08:00:00Z", "duration_seconds": 3600, "kcal": 612.4, "meters": 10240.0, "uuid": "b7a0c1de-4a55-4f0e-8a3b-1b2f6f0c9a77" }
```

followed in a later payload by the same `uuid` with a `title` and without the two figures

```json
{ "type": "56", "name": "running", "title": "Morning run", "start_time": "2026-12-01T07:00:00Z", "end_time": "2026-12-01T08:00:00Z", "duration_seconds": 3600, "uuid": "b7a0c1de-4a55-4f0e-8a3b-1b2f6f0c9a77" }
```

is held as the second record with `"kcal": 612.4` and `"meters": 10240.0` added to it.

A record without `uuid` comes from an app version before Android 1.6.0 or iOS 1.1.0. It is never sent again in another shape; key it on its type, its time fields and its value, or skip it.

`activity_rings` has no `uuid`: store a day of rings per `date` and replace it when the date comes again.

## Sequence and ordering

Every sync, deletion, backfill and Screen Time payload carries `sequence`: a counter per install that only goes up (S4). The number is taken when the payload is built and kept while the payload waits on the phone, so a payload that is sent again has the number it was built with.

Payloads normally arrive in order. They can arrive out of order when one waited in [the outbox](#the-outbox), when one was refused with `400`, `413` or `422` and offered again later, and behind any proxy that retries. They can arrive twice when the phone did not see the response.

- **The same payload again has the same `sequence` and the same bytes.** Skip it. The number alone does not say that a payload is the same one: after [a new install](#a-new-install) the numbers start again. Records would survive a repeat, but a [bucket](#buckets) without `complete` that is combined twice counts its samples twice (R10).
- **A lower `sequence` than one already applied is a late payload, not a stale one.** It holds records that no later payload repeats. Apply its records. A receiver MUST NOT drop it as a whole (R31).
- **`sequence` settles conflicts (R17).** A record or a day replaces the stored one unless the stored one came from a payload with a higher `sequence`. This one rule covers records, `daily_totals`, `activity_rings` and Screen Time days. It holds within one install. Against [a payload of an earlier install](#a-payload-of-an-earlier-install) the `timestamp` decides (R38).
- **A missing `sequence` means unknown, not 0 (R31).** Test pings and heartbeats have none, and neither do payloads of app versions before Android 1.18.0 (Screen Time: 1.21.0) and iOS 1.6.0. A payload without `sequence` applies: its records and days replace what is stored. The one thing it does not overrule is a tombstone with a later `timestamp` than its own, see [Tombstones](#tombstones).
- **A `sequence` is a whole number from 0 to 9007199254740991 (S4), and anything else is a missing one (R31).** `-1`, `1842.5`, `"1842"`, `true` and `9007199254740992` all read as no `sequence`, and the payload applies. The bound is 2^53 - 1: up to there a double holds every whole number exactly, so a parser that reads numbers as doubles, as JavaScript does, reads the same value as any other. A number counts by its value, so `1842.0` is 1842; a sender writes digits only.

On Android, `health_connect` and `screen_time` payloads share one counter, so within one `source` the numbers go up but skip. Gaps are normal on both platforms.

### Tombstones

A record from a payload with a lower `sequence` than the payload that named it in `deleted_records` stays deleted. For that, a receiver SHOULD keep each deletion as a tombstone (R18): the record type, the `uuid`, and the `sequence` and the `timestamp` of the payload that deleted it (R25). A tombstone for an Android per-sample record also matches every `<record id>#<ms>` sample of it that arrives late, and a tombstone for an iOS sleep stage keeps that stage out of a session that arrives late with it.

A deletion that arrives late does not undo a newer copy: when the stored record came from a payload with a higher `sequence` than the deletion, keep the record.

**How long.** A receiver MUST keep a tombstone at least as long as it keeps records of that type (R25). Android keeps a failed payload until it is delivered, so a late payload can arrive after any length of time, and a captured request can be sent again at any time on either platform ([security.md](security.md#replay)).

**When `sequence` cannot decide, `timestamp` does (R25).** `sequence` orders the payloads of one install. After [a new install](#a-new-install) the receiver forgets the stored numbers, and a tombstone can no longer be compared by `sequence` with what arrives. Without another rule, a payload of the old install that is sent again, from a captured request, would bring a deleted record back. So:

- When the tombstone and the arriving payload both have a `sequence` of the same install, `sequence` decides, as above.
- In every other case, because the tombstone's `sequence` was forgotten at a new install, because the payload comes from an earlier install (R38), or because the tombstone or the payload never had one, a record with that `uuid` stays deleted when it arrives in a payload whose `timestamp` is earlier than the `timestamp` kept with the tombstone. A payload with the same or a later `timestamp` stores it again. The same `timestamp` counts as not earlier, so that a record in the payload that carried the deletion is stored, as [Deletions](#deletions) asks.

A new install builds its payloads after everything the old install built, so its records pass, also one that is written again under a deleted `uuid`. A payload from before the deletion does not, however it arrives. Compare the instants, not the strings, and read them by the one [grammar](payload.md#times) (R40): Android writes a fraction of a second and iOS does not.

A receiver MAY apply the `timestamp` test next to `sequence` in the first case as well, and keep a record deleted when either says the payload is older, as the [reference receivers](../receivers/) do. Within one install the two orders agree, unless the phone's clock was set back between two payloads.

```json
{ "timestamp": "2026-12-01T09:00:00Z", "source": "health_connect", "app_version": "1.36.0", "sequence": 80,
  "deleted_records": [ { "type": "nutrition", "uuid": "abde87cd-1097-47ca-a262-0fdfe0a0b795" } ] }
```

leaves the tombstone `nutrition`, `abde87cd-1097-47ca-a262-0fdfe0a0b795`, sequence `80`, timestamp `2026-12-01T09:00:00Z`. The app is installed again and its first payload has `"sequence": 1` and `"timestamp": "2026-12-03T08:00:00Z"`: the receiver forgets the `80`. A copy of the old payload with `"sequence": 50` and `"timestamp": "2026-11-30T20:00:00Z"`, which carried that meal, then arrives again. Its `timestamp` is earlier than the tombstone's, so the meal stays deleted.

### A new install

The counter belongs to an install. After the app's data is cleared, after a reinstall, or when another phone takes over the address, the numbers start again from a low value. A restored Android backup can also bring back an older counter. Every payload of the new install would then lose every conflict against the old one: today's `daily_totals` would freeze, edits would be ignored, and old tombstones would block records for good. So `sequence` only orders payloads within one install.

A receiver SHOULD recognise a new install (R19): a payload whose `sequence` is lower than the highest one applied, and whose `timestamp` is later than the `timestamp` of that payload, comes from a new install. A late payload of the same install keeps the `timestamp` it was built with, which is earlier, so it never matches. On a new install, forget the stored `sequence` numbers of this address, the applied ones included (or compare on the pair of an install count and `sequence`), remember the payload's `timestamp` as the start of the current install, and apply the payload. Keep the tombstones themselves, and keep the `timestamp` of every stored record, day and tombstone: from then on it is what orders them against the old install (R25, R38).

### A payload of an earlier install

A new install does not stop the payloads of the old one. The old phone still delivers what was in its outbox after another phone took over the address, a proxy retries, and a captured request can be sent again at any time ([security.md](security.md#replay)). Such a payload often has a higher `sequence` than anything the new install has sent. By `sequence` it would win every conflict: an old total of a day would replace the newer one, and an old copy of a record would undo an edit. So a receiver that lets `sequence` settle conflicts tells such a payload apart and orders it by `timestamp` (R38):

- **Which payload.** A payload that carries a `sequence`, and whose `timestamp` is earlier than the start of the current install, comes from an earlier install. The start is the `timestamp` of the payload the install was recognised by. Before a receiver has recognised a new install there is no such payload.
- **Its `sequence` compares with nothing.** It does not count toward the highest `sequence` applied, so it never makes the next payload of the current install look like one more new install. What is stored from it is stored with its `timestamp` and without a `sequence`.
- **`timestamp` decides.** A record or a day in it does not replace a stored one that came from a payload with a later `timestamp`. A deletion in it does not remove a stored record that came from a payload with a later `timestamp`; its tombstone is kept with the `timestamp` of the deleting payload, and R25 compares that from then on. What came from a payload with the same or an earlier `timestamp` is replaced, so a record the receiver did not hold yet is stored, and the same payload twice changes nothing.
- **The same reading everywhere.** Every rule on this page that says "unless the stored one came from a payload with a higher `sequence`" reads "with a later `timestamp`" for such a payload: records (R17), days and the fields of `daily_totals` (R20), `activity_rings`, Screen Time days, and the iOS nights and periods that overlap (R21).
- **A missing time decides nothing.** A payload whose `timestamp` is missing, or does not match the [grammar](payload.md#times) (R40), is never taken for a new install or for a payload of an earlier one. A stored record or day without a readable `timestamp` is replaced by what arrives.

Within one install `sequence` decides as before, also when the phone's clock was set back between two payloads, as long as it stays after the start of the install.

An example. The last payload of an install:

```json
{ "timestamp": "2026-12-01T09:00:00Z", "source": "health_connect", "app_version": "1.36.0", "sequence": 49,
  "daily_totals": [ { "date": "2026-12-01", "steps": 800 } ] }
```

The app is installed again, and its first payload arrives:

```json
{ "timestamp": "2026-12-01T18:00:00Z", "source": "health_connect", "app_version": "1.36.0", "sequence": 1,
  "daily_totals": [ { "date": "2026-12-01", "steps": 5000 } ] }
```

A lower `sequence` and a later `timestamp`: a new install, which starts at 18:00. The day is 5000 steps. Then a payload of the old install arrives late:

```json
{ "timestamp": "2026-12-01T10:00:00Z", "source": "health_connect", "app_version": "1.36.0", "sequence": 50,
  "daily_totals": [ { "date": "2026-12-01", "steps": 1000 } ],
  "steps": [ { "count": 200, "start_time": "2026-12-01T09:00:00Z", "end_time": "2026-12-01T10:00:00Z", "uuid": "3c1f0a52-7d4e-4b8a-9e21-5a6b7c8d9e0f" } ] }
```

It carries a `sequence` and was built at 10:00, before the start of the current install, so it comes from the earlier one, and its 50 is not compared with the 1. The stored day came from a payload built at 18:00, which is later: the day stays at 5000 steps. The steps record is new to the receiver and is stored, with the `timestamp` of 10:00 and without a `sequence`. A copy of that record in a later payload of the new install replaces it.

## The outbox

A payload that was not delivered stays in a queue on the phone, the outbox, and is sent again, oldest first, at the start of the next sync. It goes to the addresses, headers and secrets configured at that moment, so a corrected secret also delivers what was queued before the correction.

- The queue stops at the first payload that fails again, so the order holds while a receiver is down or its setup is wrong.
- A payload refused with `400`, `413` or `422` is skipped instead, and stays queued for a week. The payloads behind it are sent, so they can arrive before it. Android offers it again on every sync, iOS once a day.
- Android keeps every other failed payload until it is delivered. iOS drops one that is older than a week once the receiver responds to it with a failure status again; one that gets no response at all stays.
- The queue holds up to 700 health payloads. Past that the oldest is dropped, and the user is told.
- One run sends from the queue for at most 2 minutes and leaves the rest to the next.
- Test pings, heartbeats and backfill payloads are never queued.

For Screen Time, Android keeps only the newest failed payload: it replaces the one queued before it, since every Screen Time payload holds the last 7 days anyway.

A receiver sees none of this directly. What it sees is payloads that arrive late, in a burst, and now and then twice. The rules on this page are written for those three cases.

## Daily totals

`daily_totals` carries the totals per day as Health Connect or Apple Health computes them, with overlapping sources counted once. Records do not: a phone and a watch each write their own. That is why totals per day come from here (R22).

Store `daily_totals` per `date` and per field (R20). A field in a day replaces the stored field unless the stored day came from a payload with a higher `sequence`. A field that is missing from a day means unknown, not 0: keep what you have. iOS leaves one field out of a day when the query for that field failed or timed out, so that a total with a missing half does not overwrite a right figure with a lower one.

The apps never send 0 for a field without data. A figure whose records were all deleted on the phone therefore stays at its last value in the receiver.

Today's entry is a running total and grows with every sync; yesterday and the day before come along so that late data still lands. Which local day a figure belongs to is in [payload.md](payload.md#conventions).

## Sleep

A night is one `sleep` record: a session with `session_end_time`, `duration_seconds` and `stages`. `duration_seconds` is the length of the whole session, not the time asleep, and the stages cannot simply be added up.

**Count each moment once (R22).** The stages of one session can overlap, and so can sessions:

- On iOS a session holds the samples of every app and device that recorded sleep that night: an iPhone's `in_bed`, an Apple Watch's core, deep and REM sleep (sent as `light`, `deep`, `rem`), a third-party app's `sleeping`. They overlap in time.
- On Android a session's stages do not overlap, but one app can write several sessions for one night. Samsung Health writes a night up to three times: a part of it, the night with its stages, and a rougher estimate next to it, all overlapping. Two apps each write their own session as well.

How the Home Assistant integration gets the time asleep of a night, in plain words:

1. Per session, keep the stages whose `source` is the session's own `source`; a stage without a `source` (always on Android) belongs to the session. Leave out `in_bed`, which is the time in bed around the stages, not a stage.
2. Sweep the remaining stages into one timeline in which every moment counts once. Where two stages cover the same moment, the most specific one wins: `deep`, then `rem`, then `light`, then `sleeping`, then `awake`, then `out_of_bed`, then `unknown`.
3. The time asleep is the time in `deep`, `rem`, `light` and `sleeping` on that timeline.
4. Sessions of one `source` that overlap in time are versions of one night, since nobody sleeps twice at once. Count one of them: the integration takes the one with the most `deep` plus `rem`, then the most time asleep, then the longest.
5. A night belongs to the local day it ends on, its wake date, as the Health and Health Connect apps show it.

**iOS sessions can change their `uuid`.** The iOS app builds a session from stage samples (see [platforms.md](platforms.md#records-ios-builds-itself)) and derives its `uuid` from the earliest stage. The `uuid` stays the same while a night grows at its end, but it changes when a sample that starts earlier is added later (an iPhone's `in_bed` written at wake time, a third-party app that syncs late), when the earliest stage is deleted, and when the app's read window cuts the night at its start. The same night then arrives under a second `uuid`, and a receiver that only upserts on `uuid` keeps both. A receiver that stores iOS sleep sessions SHOULD replace every stored session from the same record `source` that overlaps an arriving one in time (R21). When one of those came from a payload with a higher `sequence`, keep the stored ones and drop the arriving session instead. Apply this against sessions stored from earlier payloads, not between the sessions of one payload: the iOS app can split one night into two sessions that overlap (see [platforms.md](platforms.md#records-ios-builds-itself)), and both arrive together.

**A stage deletion does not send the night again.** On iOS a sleep deletion names a stage, by `stages[].uuid`, not the session, and the app only rebuilds a session around samples that were added. A receiver that stores sleep sessions SHOULD remove the stage from the stored session that holds it, keep the session's other fields, and recompute what it derived from it; it drops the session when no stage is left (R35).

On Android, sessions of one `source` that overlap are versions of one night (step 4 above), not a night that changed its `uuid`: keep them, and count one.

**Menstruation periods behave the same way.** iOS derives a `menstruation_period` from flow days and its `uuid` from the first flow day. It changes when an earlier flow day is logged, when the first one is deleted, and for a period longer than 14 days, of which a sync only sees the last part. Two periods that join when a missed day is logged leave the later one's `uuid` behind. Replace a stored iOS period from the same `source` that overlaps an arriving one, with the same `sequence` condition (R21). `menstruation_period` is never named in `deleted_records`: drop a stored iOS period whose flow days were all deleted.

## Deletions

A record that is deleted on the phone leaves nothing for a sync to read, so the sender names it:

```json
"deleted_records": [
  { "type": "nutrition", "uuid": "abde87cd-1097-47ca-a262-0fdfe0a0b795" }
]
```

For each entry, drop the stored record with that `uuid` from the record type named by `type` (R8).

- **Per-sample types on Android.** A deletion in `heart_rate`, `speed`, `power`, `cycling_pedaling_cadence`, `steps_cadence` or `skin_temperature` names the Health Connect record, while its samples arrived as `<record id>#<epoch milliseconds>`. Drop every stored sample whose `uuid` starts with that id followed by `#`. Such a record is always sent with all of its samples, so when samples of a record id arrive, a receiver can also replace every stored sample of that id with the ones in the payload; that removes samples the source took out when it rewrote the record.
- **An unknown `uuid` is not an error.** The record may never have reached this receiver. Ignore it.
- **A deleted `uuid` can come back.** Some sources revise a record by deleting it and writing it again under the same id. When a record arrives in a payload with a higher `sequence` than the one that deleted it, store it again. Where `sequence` cannot be compared, `timestamp` takes its place: the payload must not be older than the deletion (R25, [Tombstones](#tombstones)).
- **Deletions first.** Within one payload, apply `deleted_records` before the records. Android 1.18.0 to 1.21.0 could name a `uuid` as deleted and send it as a record in the same payload; the current apps never do.
- **A deletion can arrive twice.** Dropping a record that is already gone changes nothing.
- **iOS** has its own cases: a sleep deletion names a stage ([Sleep](#sleep)), and an active energy sample is named under both `active_calories` and `total_calories`. See [platforms.md](platforms.md#deletions-on-ios).

Deletions come with the first payload of a sync. When a deletion is the only news, it gets a payload of its own, without record arrays and without `daily_totals`.

Two limits:

- The sender tracks deletions from the first sync of a type on. Deletions from before that were never visible to it.
- Some payloads cannot vouch for a type. Those types are named in `deletions_unavailable`: the platform forgot its change feed for the type, did not answer in time, or had more changes than one sync reads. Deletions of those types may be missing. On Android a backfill window that ends with `"window_complete": true` holds everything the phone has in it, see [Backfill](#backfill). iOS never vouches for a window. Only the user can start a backfill, so a receiver that cannot tolerate missing deletions SHOULD tell the user which types are affected and suggest a backfill of the range.

A deletion in a bucketed series still names the record's `uuid`. A receiver that only holds the buckets does not have that `uuid` and ignores it. A stored bucket therefore keeps counting a deleted record until its window is sent again with `complete`. Take day totals from `daily_totals`, which do reflect deletions.

## Buckets

A series the user set to a resolution arrives as [buckets](payload.md#buckets). A receiver that stores buckets keys them on the record type and `bucket_start` (R33). Windows are aligned to the clock in UTC, so buckets from different syncs line up.

A window is normally sent once, after it has closed. It can still come again: a watch uploads hours later, a source rewrites its last hour, a record is edited, a backfill sends the range again. What to do with a bucket for a window that is already stored depends on one field, and a receiver that stores buckets MUST follow it (R33):

- **`"complete": true`: replace the stored window.** The bucket holds every record the window had when it was built. Adding it to the stored one would count records twice. Only accumulated series (`total`) carry it.
- **No `complete`: combine with the stored window.** The bucket holds only what changed. Add the `sample_count`s, add the `total`s, take the smaller `min` and the larger `max`, and weight the averages:

  ```
  avg = (avg1 * n1 + avg2 * n2) / (n1 + n2)
  ```

  Measured series (`avg`, `min`, `max`) always arrive this way. An accumulated series arrives this way when the sender could not read the whole window.

Combining the same bucket twice counts it twice, so a receiver that stores buckets does not apply the same payload twice (R10). Remember a hash of each body whose buckets went in. The `sequence` alone is not enough across installs: after a new install the numbers start again, and a payload of the earlier install can arrive once more.

In a backfill, Android sends the buckets of an accumulated series whole, with `complete: true`, in the first payload of each backfill window. The buckets of a measured series carry no `complete` and are built from each payload's own samples, so one bucket can be spread over several payloads of a window and has to be combined. When the receiver already held that window from a sync, combining it again doubles its `sample_count`; `avg`, `min` and `max` stay right, since the same samples are counted again.

## Backfill

A backfill is the user asking the app to send history: a length from 30 days to 5 years, or everything. It goes out in [windows of 72 hours](payload.md#backfill-fields), oldest first, as many payloads per window as the records need, up to 400 on Android.

- The records are the ones a sync sends, with the same `uuid`s. What the receiver already has is replaced by itself.
- Every payload of a window carries `daily_totals` for the whole days the window touches, when those days have data, so a receiver that keeps history gets the real total for each past day. A day cut by a window bound comes in both windows, with the same figures, on both platforms.
- Backfill payloads carry `sequence` from the same counter as syncs.
- A backfill payload that fails is not queued. The backfill stops, and when the user runs it again it sends that window again from its first payload.

`window_complete` says whether the window was sent in full:

- **`true`, on the last payload of a window (Android only).** Every record the phone holds in that window, of every type the window read, has now been sent. A window reads every type the user sends, and every type a payload read has a key in that payload's `_diagnostics`. An empty window still sends one payload with `true` (and `_diagnostics`), which is what tells an empty window from one that was not sent.
- **`false`.** More payloads of the window follow, or the backfill stopped at this window: a type could not be read, or the window needed more than 400 payloads. Then it sends the window again from its first payload when it runs again. A receiver drops nothing on `false` (R9).

With `true`, a receiver MAY reconcile deletions the sender could not report: it treats as deleted a stored record that meets all of these, and keeps every other record (R9):

- Its record type is a key of `_diagnostics` in a payload of this window.
- It lies entirely inside the window: its `start_time` (or `time`, or for `sleep` its `session_end_time` minus `duration_seconds`) is at or after `window_start`, and its end is before `window_end`. A record that crosses a window bound is sent with each window it overlaps, so a record entirely inside is certainly sent when it still exists.
- No payload of this window carried its `uuid`.
- It is not a bucket. Buckets have no `uuid`; a bucketed series is reconciled by its `complete` buckets instead.

A record type the user switched off, or switched on after the record was stored, is not read by the window and keeps its records.

iOS always sends `false`, because Apple Health does not tell an app whether it was allowed to read a type. A receiver therefore cannot reconcile deletions from an iPhone's backfill.

## Screen Time

Android only. Every [Screen Time payload](payload.md#screen-time-payload) holds the last 7 days again, recomputed on the phone.

- Store a day per `date`, with the `sequence` of the payload that wrote it. A day replaces the stored one unless the stored one came from a payload with a higher `sequence`, the rule of [Sequence and ordering](#sequence-and-ordering). A payload without `sequence` (before Android 1.21.0) always applies.
- The newest is the payload with the highest `sequence`, not the one that arrived last.
- Do not ignore a late payload as a whole: its oldest date may be one that no newer payload covers.
- Replace a day's `apps` as a whole. When the user changes which apps are sent, the days that come again no longer hold the apps that were filtered out.
- `slots` follow the same rule per day: replace a day's slots as a whole. A day that arrives without the `slots` key keeps the `slots` and `slot_minutes` already stored (R34): take the rest of the day from the arriving one and carry those two over. A day with `"slots": []` had no use, and replaces the stored slots with none.

After more than a week without a delivery, the days that fell out of the 7-day range are lost.
