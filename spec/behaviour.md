# Behaviour

What the sender does over time, and what a receiver does with it: the same record arriving twice, payloads arriving late, deletions, buckets, backfills and Screen Time. The fields themselves are in [payload.md](payload.md).

## Contents

- [What a receiver does](#what-a-receiver-does)
- [One sender per URL](#one-sender-per-url)
- [Records and uuid](#records-and-uuid)
- [Sequence and ordering](#sequence-and-ordering)
- [The outbox](#the-outbox)
- [Daily totals](#daily-totals)
- [Deletions](#deletions)
- [Buckets](#buckets)
- [Backfill](#backfill)
- [Screen Time](#screen-time)

## What a receiver does

A receiver MUST:

1. Verify `X-Signature` over the raw body bytes before using anything from the body, when it has a secret. See [transport.md](transport.md#signature).
2. Store records keyed on `uuid`, per record type, so a record that arrives again replaces itself instead of being counted twice.
3. Apply `deleted_records`.
4. Ignore fields, top-level keys and record types it does not know, and accept a payload that lacks any optional field.
5. Store nothing from a test ping or a heartbeat.
6. Never drop stored records because of a backfill payload with `"window_complete": false`.

A receiver SHOULD:

- Respond with `2xx` within a few seconds, and keep the raw body before responding when losing a payload matters. Once the phone has a `2xx`, it does not send that payload again. Slow work can follow the response.
- Use `sequence` to settle what `uuid` cannot: a late payload, a deletion that crosses a record, the newest figure for a day.
- Take totals per day from `daily_totals`, not from adding up records.
- Accept at least 10 MB per request.

A receiver MAY ignore `_diagnostics`, `records_outside_window`, `metadata`, `writeback`, `timezone` and any record type it has no use for.

## One sender per URL

The payload does not say which phone sent it. `sequence` counts per install of the app, and nothing in a health payload names that install. A receiver that serves several phones gives each its own URL or its own secret, and keeps everything on this page per sender: the applied `sequence` numbers, the days, the stored windows.

`source` separates the two kinds of payload one Android phone sends, `health_connect` and `screen_time`. An Android phone and an iPhone send the same record types, so one receiver can take both.

## Records and uuid

`uuid` is the id the platform gave the record, and it does not change. The same record arrives again:

- after a delivery that failed or timed out, from [the outbox](#the-outbox)
- when the sender did not see the `2xx` and tries again
- in a [backfill](#backfill), which sends its whole range again
- on Android, when the source app edits the record: the same `uuid` with new content
- on iOS, when a sleep session or a menstruation period grew: the same `uuid` with a later end

So an arriving record replaces the stored record with that `uuid`. It is an upsert, not an insert and not "ignore if present". When two copies arrive out of order, the one from the payload with the higher `sequence` is the newer one.

A `uuid` identifies one record of one source. Two apps that both recorded the same walk write two records with two `uuid`s, and both are sent. `uuid` does not collapse those. Use `daily_totals` for the day, or pick one `source`.

`activity_rings` has no `uuid`: store a day of rings per `date` and replace it when the date comes again.

## Sequence and ordering

Every sync, deletion, backfill and Screen Time payload carries `sequence`: a counter per install that only goes up. The number is taken when the payload is built and kept while the payload waits on the phone, so a payload that is sent again has the number it was built with.

Payloads normally arrive in order. They can arrive out of order when one waited in [the outbox](#the-outbox), when one was refused with `400`, `413` or `422` and offered again later, and behind any proxy that retries. They can arrive twice when the phone did not see the response.

- **The same payload again has the same `sequence` and the same bytes.** Skip it. Records would survive a repeat, but a [bucket](#buckets) without `complete` that is combined twice counts its samples twice.
- **A lower `sequence` than one already applied is a late payload, not a stale one.** It holds records that no later payload repeats. Apply its records. Do not skip it as a whole.
- **`sequence` settles conflicts.** A record from a payload with a lower `sequence` than the payload that named it in `deleted_records` stays deleted. `daily_totals` for a date come from the payload with the highest `sequence` that carried that date. The same goes for a day of `activity_rings` and a day of Screen Time.
- **A missing `sequence` means unknown, not 0.** Test pings and heartbeats have none, and neither do payloads of old app versions.

On Android, `health_connect` and `screen_time` payloads share one counter, so within one `source` the numbers go up but skip. Gaps are normal on both platforms.

The counter belongs to an install. After a reinstall, or when another phone takes over the URL, the numbers start again from a low value. A receiver that orders on `sequence` can use `timestamp` next to it for that case: a payload that is lower on `sequence` but newer on `timestamp` comes from a fresh install.

## The outbox

A payload that was not delivered stays in a queue on the phone, the outbox, and is sent again, oldest first, at the start of the next sync. It goes to the receivers, headers and secrets configured at that moment, so a corrected secret also delivers what was queued before the correction.

- The queue stops at the first payload that fails again, so the order holds while a receiver is down or its setup is wrong.
- A payload refused with `400`, `413` or `422` is skipped instead, and stays queued for a week. The payloads behind it are sent, so they can arrive before it. Android offers it again on every sync, iOS once a day.
- Android keeps every other failed payload until it is delivered. iOS drops one that is older than a week once the receiver answers it with a failure status again; one that gets no answer at all stays.
- The queue holds up to 700 health payloads. Past that the oldest is dropped, and the user is told.
- One run sends from the queue for at most 2 minutes and leaves the rest to the next.
- Test pings, heartbeats and backfill payloads are never queued.

For Screen Time, Android keeps only the newest failed payload: it replaces the one queued before it, since every Screen Time payload holds the last 7 days anyway.

A receiver sees none of this directly. What it sees is: payloads that arrive late, in a burst, and now and then twice. The rules on this page make each of those harmless.

## Daily totals

Store `daily_totals` per `date` and replace a stored day with the figures from the payload with the highest `sequence` that carried that date. Today's entry is a running total and grows with every sync; yesterday and the day before come along so that late data still lands.

`daily_totals` already counts overlapping sources once. Records do not: a phone and a watch each write their own. That is why totals per day come from here.

## Deletions

A record that is deleted on the phone leaves nothing for a sync to read, so the sender names it:

```json
"deleted_records": [
  { "type": "nutrition", "uuid": "abde87cd-1097-47ca-a262-0fdfe0a0b795" }
]
```

For each entry, drop the stored record with that `uuid` from the collection named by `type`.

- **Per-sample types on Android.** A deletion in `heart_rate`, `speed`, `power`, `cycling_pedaling_cadence`, `steps_cadence` or `skin_temperature` names the Health Connect record, while its samples arrived as `<record id>#<epoch milliseconds>`. Drop every stored sample whose `uuid` starts with that id followed by `#`.
- **An unknown `uuid` is not an error.** The record may never have reached this receiver. Ignore it.
- **A deleted `uuid` can come back.** Some sources revise a record by deleting it and writing it again under the same id. When a record arrives in a payload with a higher `sequence` than the one that deleted it, store it again.
- **Deletions first.** Within one payload, apply `deleted_records` before the records. The current apps never name a `uuid` as deleted and send it as a record in the same payload.
- **A deletion can arrive twice.** Dropping a record that is already gone changes nothing.

Deletions come with the first payload of a sync. When a deletion is the only news, it gets a payload of its own, without record arrays and without `daily_totals`.

Two limits:

- The sender tracks deletions from the first sync of a type on. Deletions from before that were never visible to it.
- Some payloads cannot vouch for a type. Those types are named in `deletions_unavailable`: the platform forgot its change feed for the type, did not answer in time, or had more changes than one sync reads. Deletions of those types may be missing. To find them, compare against a [backfill](#backfill) of the range: on Android a window that ends with `"window_complete": true` holds everything the phone has in it. iOS never vouches for a window, so there a backfill shows what exists but does not prove what is gone.

A deletion in a bucketed series still names the record's `uuid`. A receiver that only holds the buckets does not have that `uuid` and ignores it.

## Buckets

A series the user set to a resolution arrives as [buckets](payload.md#buckets). Store a bucket keyed on the record type and `bucket_start`. Windows are aligned to the clock in UTC, so buckets from different syncs line up.

A window is normally sent once, after it has closed. It can still come again: a watch uploads hours later, a source rewrites its last hour, a record is edited. What to do with a bucket for a window that is already stored depends on one field:

- **`"complete": true`: replace the stored window.** The bucket holds every record the window had when it was built. Adding it to the stored one would count records twice. Only accumulated series (`total`) carry it.
- **No `complete`: combine with the stored window.** The bucket holds only what changed. Add the `sample_count`s, add the `total`s, take the smaller `min` and the larger `max`, and weight the averages:

  ```
  avg = (avg1 * n1 + avg2 * n2) / (n1 + n2)
  ```

  Measured series (`avg`, `min`, `max`) always arrive this way. An accumulated series arrives this way when the sender could not read the whole window.

Combining the same bucket twice counts it twice, so a receiver that stores buckets MUST NOT apply the same payload twice. Remember the `sequence` numbers that were applied, or a hash of each body.

## Backfill

A backfill is the user asking the app to send history: a length from 30 days to 5 years, or everything. It goes out in [windows of 72 hours](payload.md#backfill-fields), oldest first, as many payloads per window as the records need.

- The records are the ones a sync sends, with the same `uuid`s. What the receiver already has is replaced by itself.
- Every payload of a window carries `daily_totals` for the days of that window, so a receiver that keeps history gets the real total for each past day. On Android a day cut by a window bound comes in both windows, with the same figures; iOS sends the whole days of a window.
- Backfill payloads carry `sequence` from the same counter as syncs.
- A bucketed series goes out as whole windows.

`window_complete` says whether the window was sent in full:

- **`true`, on the last payload of a window (Android).** Every record the phone holds in that window has now been sent. A receiver MAY treat a `uuid` it holds in that window, and that no payload of this window carried, as deleted. This is how deletions the sender could not report are found. An empty window still sends one payload with `true`, which is what tells an empty window from one that was not sent.
- **`false`.** More payloads of the window follow, or the backfill stopped at this window and will send it again from its first payload. A receiver MUST NOT drop anything on `false`.

iOS always sends `false`, because Apple Health does not tell an app whether it was allowed to read a type. A receiver therefore cannot reconcile deletions from an iPhone's backfill.

A backfill payload that fails is not queued. The backfill stops, and when the user runs it again it sends that window again from the start.

## Screen Time

Android only. Every [Screen Time payload](payload.md#screen-time-payload) holds the last 7 days again, recomputed on the phone.

- Store a day per `date`, with the `sequence` of the payload that wrote it. Apply a day only from a payload with a higher `sequence` than the stored one.
- The newest is the payload with the highest `sequence`, not the one that arrived last.
- Do not ignore a late payload as a whole: its oldest date may be one that no newer payload covers.
- Replace a day's `apps` as a whole. When the user changes which apps are sent, the days that come again no longer hold the apps that were filtered out.
- `slots` follow the same rule per day: replace a day's slots as a whole. A day that arrives without the `slots` key keeps the slots already stored; a day with `"slots": []` had no use.

After more than a week without a delivery, the days that fell out of the 7-day range are lost.
