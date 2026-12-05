# Life Dashboard Protocol 1.2.0

Version 1.2.0, 2026-12-05. Changes follow [Versioning](#versioning).

The Life Dashboard Protocol is how a phone sends its health data and screen time to a server of the user's choice. An app on the phone reads Health Connect (Android) or Apple Health (iOS), and on Android the phone's screen time, and posts what changed as JSON to an address the user entered. The request is signed with HMAC-SHA256 when the user set a secret. There is no service in between: the phone talks to the receiver directly.

This specification describes what the two Life Dashboard apps send today, so that anyone can write a receiver for it. It also says what another sender follows to send the same payloads: the [sender rules](#sender-must), a `source` value of its own ([payload.md](payload.md#the-source-field)) and a landing page of its own for [pairing](pairing.md#landing-pages). It covers the HTTP request only. The apps can also publish to an MQTT broker; those topics are not part of this specification.

## Contents

- [Start here](#start-here)
- [Documents](#documents)
- [Terms](#terms)
- [Conformance](#conformance)
- [Versioning](#versioning)
- [Specification and app versions](#specification-and-app-versions)
- [Problems and changes](#problems-and-changes)
- [References](#references)
- [Licence](#licence)

## Start here

To write a receiver, read in this order:

1. [transport.md](transport.md): the request, the signature and what each response status does on the phone.
2. [payload.md](payload.md) up to [Records](payload.md#records): the kinds of request and the conventions for times, dates, numbers and units.
3. [behaviour.md](behaviour.md): repeats, late payloads, deletions, sleep, daily totals and backfill.
4. [Conformance](#conformance) below: every requirement in one list.
5. The record types you need in [payload.md](payload.md#record-types), and [platforms.md](platforms.md) where Android and iOS differ.
6. Run your receiver against the [vectors](../vectors/).

Read [security.md](security.md) before you expose a receiver to the internet. [pairing.md](pairing.md) and [answers.md](answers.md) are optional parts.

## Documents

| Document | What it covers |
|---|---|
| [transport.md](transport.md) | The HTTP request, `X-Signature`, response statuses, retries, timeouts, redirects, request size, the test ping |
| [payload.md](payload.md) | The body: every key, type and unit, with examples |
| [behaviour.md](behaviour.md) | What happens over time and what a receiver does with it: `uuid`, `sequence`, deletions, sleep sessions, daily totals, buckets, backfill |
| [platforms.md](platforms.md) | What Android sends, what iOS sends, and where the same key means something else |
| [exercise-types.md](exercise-types.md) | Every exercise `type` and `name` the apps send, and which Android and iOS values mean the same activity |
| [security.md](security.md) | What the signature protects and what it does not, TLS, secrets, pairing links, health data at rest, replay |
| [pairing.md](pairing.md) | Optional: the pairing link and QR code that give the app a receiver's address and secret in one scan |
| [answers.md](answers.md) | Optional: a signed response from the receiver, which can carry measurements back to the phone |
| [payload.schema.json](../schema/payload.schema.json) | JSON Schema (draft-07) for every request body of both apps |
| [vectors/](../vectors/) | Test vectors: bodies, secrets, signatures, and what a receiver holds afterwards |
| [receivers/](../receivers/) | Reference receivers in Python and TypeScript |

## Terms

- **Sender**: the software that builds payloads and makes the requests. The Life Dashboard app for Android and the one for iOS are the first two; any other app or script that follows the [sender rules](#sender-must) is one too. "The app" and "the phone" in this specification mean the sender, and "the apps" the two Life Dashboard apps.
- **Install**: one installation of a sender on one phone. `sequence` counts per install.
- **Receiver**: the software that takes the requests. A Home Assistant integration, a script, a workflow tool, your own backend.
- **Address**: the URL the user entered in the sender for one receiver. `https://`, or `http://` where S8 allows it.
- **The user's own network**: an address whose host is an IP address in a private range (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), a loopback address (`127.0.0.0/8`, `::1`), a link-local address (`169.254.0.0/16`, `fe80::/10`), an IPv6 unique local address (`fc00::/7`), or a name that ends in `.local`. S8 and R26 use this term.
- **Request**: one HTTP `POST` from a sender to an address. **Response**: the HTTP response to it.
- **Payload**: the JSON body of a request. Every request has one. A **Screen Time payload** has `source` `screen_time`; a payload with any other `source` is a **health payload**. The apps send `health_connect` (Android) and `healthkit_ios` (iOS), and another sender sends a value of its own, see [payload.md](payload.md#the-source-field).
- **Test ping**: a request with `"test": true` that proves the address and the secret work.
- **Heartbeat**: a health payload that carries a `writeback` block and nothing else to act on: no record arrays, no `daily_totals`, no `activity_rings`, no `deleted_records`, no `deletions_unavailable` and no `records_outside_window`. A payload with a `writeback` block and deletions is a deletion payload, not a heartbeat, and its deletions are applied. Today only the Android app sends heartbeats, see [payload.md](payload.md#test-ping-and-heartbeat).
- **Record type**: a top-level key of a payload whose value is an array of records, such as `steps`. The same word is the `type` in `deleted_records`.
- **Record**: one object in such an array: a steps interval, a weight, a night of sleep, or on Android one sample of a Health Connect record.
- **Session**: a record over a period that holds parts of its own: a night of `sleep` with its `stages`, or an `exercise` with its segments and laps.
- **Sync**: one run of the sender. It sends the records that are new or changed since the last one, in one or more payloads.
- **Backfill**: the user asking the app to send history again, in windows, see [behaviour.md](behaviour.md#backfill).
- **Bucket**: one value per time window that replaces the records of a series, see [payload.md](payload.md#buckets).
- **Answer**: the signed JSON object a receiver can put in a response, see [answers.md](answers.md). Optional.

## Conformance

MUST, MUST NOT, SHOULD, SHOULD NOT and MAY are requirements only when written in capitals, as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)). They are used only where delivery or stored data depends on them. A sentence without one of these words explains a requirement or describes what the apps do; it is not a requirement by itself.

This section is the one list of requirements. The other documents explain them and refer to them by number; they do not add requirements of their own, except [pairing.md](pairing.md) and [answers.md](answers.md) for a receiver or a sender that implements those optional parts.

- A **conforming receiver** meets every rule under [Receiver: MUST](#receiver-must): R1 to R13, R25, R27 and R29 to R33.
- A **conforming sender** meets every rule under [Sender: MUST](#sender-must): S1 to S12. The Life Dashboard apps at the versions under [Specification and app versions](#specification-and-app-versions) are the senders this version describes; a sender that is not one of them follows the same rules.
- Rules keep their number for good. A later version appends new ones after the highest number, so the numbers under a heading are not consecutive: R1 to R24 and S1 to S7 are from version 1.0, R25 to R37 and S8 to S17 from version 1.2 ([what that means for a 1.1 receiver](#rules-added-in-12)).
- [transport.md](transport.md), [payload.md](payload.md), [behaviour.md](behaviour.md) and this page are normative. [platforms.md](platforms.md), [exercise-types.md](exercise-types.md), the examples, the descriptions in the schema and the reference receivers are informative. Where an informative part disagrees with a normative one, the normative one decides and the difference is an error to report.

### Receiver: MUST

- **R1** When it has a secret, a receiver MUST verify `X-Signature` over the raw body bytes as they arrived, before it parses or uses anything from the body. [How](transport.md#signature)
- **R2** It MUST compare `sha256=` followed by the lowercase hex with the whole header value, in constant time. A missing header, a header without the `sha256=` prefix and any other difference are a mismatch. [How](transport.md#signature)
- **R3** It MUST respond to a mismatch with `401` (`403` has the same effect on the phone) and use nothing from that body. [Why](transport.md#responses)
- **R4** It MUST ignore fields it does not know, at every level of the payload, and record types (top-level keys) it does not know. It MUST NOT reject a payload, or drop the rest of it, because of a value it does not know in a field that names a kind, such as a sleep `stage`, an exercise `type` or the top-level `source`.
- **R5** It MUST NOT rely on an optional field being present, on a field being absent, or on the order of keys.
- **R6** It MUST NOT store records, days or deletions from a test ping or a heartbeat. A heartbeat is what [Terms](#terms) defines, and nothing else: a payload with a `writeback` block that also carries deletions is applied. [More](transport.md#test-ping)
- **R7** A receiver that stores records MUST key them on `uuid` per record type, so that a record that arrives again replaces the stored copy. [More](behaviour.md#records-and-uuid)
- **R8** A receiver that stores records MUST apply `deleted_records`, before the records of the same payload, including the `<record id>#` rule for Android per-sample types. [More](behaviour.md#deletions)
- **R9** It MUST NOT drop stored records because of a backfill payload with `"window_complete": false`, and MUST NOT drop records of a type the backfill window did not read. [More](behaviour.md#backfill)
- **R10** A receiver that stores [buckets](payload.md#buckets) MUST NOT apply the same payload twice. [More](behaviour.md#buckets)
- **R11** It MUST NOT read a body whose `protocol` has a major version other than `1` as a 1.x payload. It MUST accept a body whose `protocol` has major version `1`. [More](#a-later-major-version)
- **R12** A receiver that does not implement the [signed answer](answers.md) MUST NOT put an `X-Signature` header on a response, MUST NOT put a `life_dashboard_signed` key in a response body, and MUST NOT put a `life_dashboard` object with a `signed_body` key in it. [Why](transport.md#test-ping)
- **R13** It MUST NOT reject a payload because its `timestamp` is old. Payloads from the outbox and from a backfill are legitimately old. [More](security.md#replay)
- **R25** A receiver that keeps tombstones (R18) MUST keep with each the `timestamp` of the payload that deleted the record, and MUST keep a tombstone at least as long as it keeps records of that type. Where the `sequence` of a tombstone and of an arriving payload cannot be compared, because they come from different installs (R19) or one of them has none, it MUST NOT store a record with that `uuid` again from a payload whose `timestamp` is earlier than the tombstone's. [More](behaviour.md#tombstones)
- **R27** A receiver, a pairing flow or anything else that generates a secret for the user MUST take at least 32 bytes from a cryptographically secure random generator and write them without losing entropy, such as 64 hex characters. [More](security.md#secrets)
- **R29** It MUST parse the body as JSON in UTF-8, as [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259) defines it, and MUST NOT store anything from a body that is not: one with bytes that are not UTF-8, or with a token JSON does not have, such as `NaN` or `Infinity`. It SHOULD respond to such a body with `400`. [More](transport.md#parsing-the-body)
- **R30** It MUST read `"protocol": null` as a body without `protocol`, so as 1.x. [More](transport.md#parsing-the-body)
- **R31** It MUST NOT read a missing `sequence` as `0`, and MUST NOT drop a payload as a whole because it has no `sequence` or a lower one than a payload it applied before: a late payload holds records that no later payload repeats. [More](behaviour.md#sequence-and-ordering)
- **R32** A receiver that uses `sequence` MUST compare it only between payloads of one sender, and MUST keep what it holds about it (the numbers it applied, the `sequence` of stored records and days, the tombstones) per sender. [More](behaviour.md#one-sender-per-address)
- **R33** A receiver that stores [buckets](payload.md#buckets) MUST key them on the record type and `bucket_start`, MUST replace what it holds for a window when a bucket for it arrives with `"complete": true`, and MUST combine a bucket without `complete` with what it holds. [More](behaviour.md#buckets)

### Receiver: SHOULD

- **R14** It SHOULD respond with `2xx` within a few seconds, and keep the raw body before it responds when losing a payload matters. [More](transport.md#timeouts)
- **R15** It SHOULD require a secret, and SHOULD use a generated one. [More](security.md#secrets)
- **R16** It SHOULD respond with `400` to a body whose `protocol` has a major version other than `1`, so that the user sees a failure. [More](#a-later-major-version)
- **R17** It SHOULD let `sequence` settle conflicts: skip a payload it already applied, apply a late payload's records, and keep a record or a day unless the stored one came from a payload with a higher `sequence`. [More](behaviour.md#sequence-and-ordering)
- **R18** It SHOULD keep deletions as tombstones, so that a late payload does not bring a deleted record back. [More](behaviour.md#tombstones)
- **R19** It SHOULD recognise a new install and stop comparing its `sequence` numbers with the old install's. [More](behaviour.md#a-new-install)
- **R20** It SHOULD merge `daily_totals` per field, keeping a stored field that a newer day leaves out. [More](behaviour.md#daily-totals)
- **R21** A receiver that stores iOS sleep sessions or menstruation periods SHOULD replace a stored one from the same record `source` that overlaps an arriving one in time, unless the stored one came from a payload with a higher `sequence`. [More](behaviour.md#sleep)
- **R22** It SHOULD take totals per day from `daily_totals`, not from adding up records, and SHOULD count each moment of a night once. [More](behaviour.md#daily-totals)
- **R23** It SHOULD accept at least 10 MB per request, and bound and time the read of the body before the signature check. [More](transport.md#size-and-batching)
- **R24** It SHOULD keep a record whose kind it does not know, and treat it as an unknown kind.
- **R26** It SHOULD be reachable over `https://`. It SHOULD give out a plain `http://` address, in a pairing code or in its instructions, only when that address is on [the user's own network](#terms). [More](security.md#tls-and-plain-http)
- **R28** A receiver that stores `heart_rate_variability` SHOULD NOT put RMSSD and SDNN values into one series. The method of a record is its `method`; without one it is RMSSD when the payload's `source` is `health_connect`, SDNN when it is `healthkit_ios`, and unknown for any other `source`. [More](payload.md#heart-rate-variability)
- **R34** A receiver that stores records SHOULD keep a stored `exercise` record's `kcal` or `meters` when a newer copy of the same `uuid` leaves that field out, and SHOULD keep a stored Screen Time day's `slots` and `slot_minutes` when that day arrives again without the `slots` key. [More](behaviour.md#records-and-uuid)
- **R35** A receiver that stores sleep sessions SHOULD apply a `sleep` deletion whose `uuid` is that of a stage (`stages[].uuid`) by taking that stage out of the stored session that holds it, and SHOULD drop the session when no stage is left. [More](behaviour.md#sleep)
- **R36** It SHOULD keep the payload's `source` with what it stores, so that data from different senders can be told apart. [More](payload.md#the-source-field)
- **R37** A receiver that assigns a record to a local day SHOULD use the record's own offset (`metadata.zone_offset`, `metadata.start_zone_offset`) when it is present and the payload's `timezone` otherwise, never the UTC date, and SHOULD take a `daily_totals` day under the `date` the sender gave it. [More](payload.md#which-day-a-record-belongs-to)

A receiver MAY ignore `_diagnostics`, `records_outside_window`, `metadata`, `writeback`, `timezone` and any record type it has no use for. It MAY respond with `400` to a signed body that is not a JSON object, MAY skip one UTF-8 byte order mark at the start of a body before it parses it ([transport.md](transport.md#parsing-the-body)), and MAY reconcile deletions from a complete backfill window as [behaviour.md](behaviour.md#backfill) describes.

### Sender: MUST

- **S1** A sender MUST make a `POST` whose body is one JSON object in UTF-8 ([RFC 8259](https://www.rfc-editor.org/rfc/rfc8259)), with `Content-Type` `application/json`.
- **S2** With a secret, it MUST send `X-Signature: sha256=<hex>`: the lowercase hex of HMAC-SHA256 over the exact bytes of the body, with the UTF-8 bytes of the secret as the key.
- **S3** It MUST give every record, except `activity_rings` and buckets, a `uuid` that stays the same every time that record is sent.
- **S4** It MUST send `sequence` on sync, deletion, backfill and Screen Time payloads: a counter per install that goes up with every payload built, taken when the payload is built and kept while it waits to be sent again.
- **S5** It MUST write every time as an instant in UTC in [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339) form with `Z`, except `slots[].start` in a Screen Time payload, which carries the phone's offset.
- **S6** A body of a 1.x version MUST either leave `protocol` out or carry a `protocol` with major version `1`. A body of any later major version MUST carry `protocol`.
- **S7** A test ping MUST carry `"test": true` and no records.
- **S8** A sender MUST NOT turn an `https://` address into `http://`, by itself or by following a redirect. It MUST NOT send to a plain `http://` address outside [the user's own network](#terms) unless the user asked for exactly that: by entering or confirming that address as `http://`, or through a setting that allows plain HTTP. [More](security.md#tls-and-plain-http)
- **S9** A sender that generates a secret MUST generate it as R27 says.
- **S10** A body MUST NOT start with a byte order mark and MUST NOT hold a token JSON does not have, such as `NaN` or `Infinity`: a field without a finite value is left out. [More](transport.md#parsing-the-body)
- **S11** `source` MUST be `screen_time` on a Screen Time payload and on no other. A sender that is not a Life Dashboard app MUST NOT send `health_connect` or `healthkit_ios`; it MUST send a value of its own that matches `^[a-z][a-z0-9_.-]{1,63}$`, the same one on every payload. [More](payload.md#the-source-field)
- **S12** A sender whose `source` is not `health_connect` or `healthkit_ios` MUST send `method` on every `heart_rate_variability` record. [More](payload.md#heart-rate-variability)

### Sender: SHOULD

- **S13** A sender SHOULD warn the user before it sends plain HTTP to an address outside [the user's own network](#terms). [More](security.md#tls-and-plain-http)
- **S14** A sender SHOULD warn when the user enters a secret shorter than 32 characters. It still accepts the secret: receivers with a short one exist. [More](security.md#secrets)
- **S15** A sender SHOULD let the user choose per address which record types go there, and SHOULD ask before it sends cycle tracking types to an address that did not get them before. [More](security.md#what-each-address-gets)
- **S16** A sender that is not a Life Dashboard app SHOULD start its `source` with a name it controls, such as a reversed domain name: `com.example.healthapp`. [More](payload.md#the-source-field)
- **S17** A sender SHOULD send `method` on every `heart_rate_variability` record. The apps do not yet, which is why R28 reads their `source`. [More](payload.md#heart-rate-variability)

## Versioning

The specification has a version of its own, `MAJOR.MINOR.PATCH`, as in [Semantic Versioning 2.0.0](https://semver.org/). It is not the version of an app. "1.0" names the wire format; the third number only changes the text.

- **Patch** (1.0.x): wording, examples, and corrections that bring the text in line with what the listed app versions send, also when a correction changes a table or the schema.
- **Minor** (1.x.0): additions a receiver for an earlier 1.x keeps working with. A new optional field. A new record type, which is a new top-level key. A new value of a field that names a kind, such as a sleep `stage`, an exercise `type` or the top-level `source`. R4 is what makes these safe.
- **Major** (x.0.0): anything a receiver for the previous version can break on. A field or record type removed or renamed, a type or unit changed, a field that keeps its name and changes its meaning, a change to the signature.

What the version covers: the request (method, headers, signature), the fields in [payload.md](payload.md), the rules in [behaviour.md](behaviour.md), what each response status does to the queue in [transport.md](transport.md#responses), the pairing link and the signed answer. A change in what the sender does with a status, such as a status that starts to lose data where it kept it, is a major version; a change that keeps more data is a minor one.

Not covered, and free to change in any version: the contents of `_diagnostics`, the text of a test ping's `message`, text the apps show the user, and the sender's limits (records per payload, payloads per sync, queue size, timeouts, number of retries). A receiver cannot depend on those.

A minor version does not change what a rule of an earlier 1.x asks, and it does not make a receiver of an earlier 1.x misread a payload. It can add rules: about a field it adds, and where an earlier version left open what happens to stored data.

### Rules added in 1.2

Version 1.2 adds R25 to R37 and S8 to S17. Most of them give a number and a requirement word to what [behaviour.md](behaviour.md), [payload.md](payload.md) and [security.md](security.md) described since 1.0: R31 to R33, R35 and R37. These ask for something new:

| Rule | New in 1.2 |
|---|---|
| R25 | The `timestamp` kept with a tombstone, which decides after a new install |
| R26, S8, S13 | When plain HTTP is in order |
| R27, S9, S14 | 32 bytes for a generated secret, where [pairing.md](pairing.md#the-secret) asked for 128 bits; a warning for a short typed one |
| R28, S12, S17 | `method` on `heart_rate_variability` |
| R29, R30, S10 | One way to parse a body: strict JSON in UTF-8, `"protocol": null` as absent |
| R34 | `kcal`, `meters` and `slots` kept when a newer copy leaves them out, a rule the reference receivers did not follow before 1.2 |
| R36, S11, S16 | `source` values of other senders |
| S15 | A choice of record types per address, which the apps do not offer yet |

A receiver that conformed to 1.1 reads every 1.2 payload as before. It conforms to 1.2 once it also meets R25, R27 and R29 to R33.

The pairing link (`v`), the readings protocol (`writeback.protocol`), the signed body (`life_dashboard_signed`) and the answer key label (`life-dashboard-response-v1`) each carry a number of their own. A new value of one of them is a major version of this specification, unless the old value keeps working next to it.

A field reaches the wire only after a released version of this specification describes it: an addition is a minor version here first, and then an app release. Both apps check this in CI against the schema of a release. That is the policy of this project; [CONTRIBUTING.md](../CONTRIBUTING.md) says how a change flows.

### A later major version

A 1.x body does not have to say its version: the apps at the versions below send no `protocol` field, and a body without one is protocol 1.x.

A body of a later major version carries `"protocol": "<major>.<minor>"`, a string such as `"2.0"` (S6). A receiver that sees a `protocol` whose major is not `1` does not read the body as 1.x (R11) and responds with `400` (R16), so that the user sees the failure in the app. A `protocol` with major `1`, such as `"1.1"`, is reserved for later minor use and is accepted (R11).

### The schema

The schema follows the same rule: its objects accept properties it does not name. Use it in tests and tools. A receiver that checks live traffic against it SHOULD log a failure and not refuse the payload for it: a later minor version can add a value that an `enum` of this version does not list, and a payload refused with `400` or `422` is dropped by the phone after a week. The fields the schema closes with an `enum` are `flow`, `result`, `appearance`, `sensation`, `protection_used`, `meal_type`, `relation_to_meal`, `body_position`, `measurement_location`, `method`, `phase`, `classification`, `recording_method`, `device.type`, the values of `_resolutions` and `app_filter`. A sleep `stage`, an exercise `type` and, from 1.2, the top-level `source` are not closed: `source` has a pattern.

From 1.2 the schema also gives a plausible range to values that have one, with `minimum`, `maximum` and `exclusiveMinimum`: percentages from 0 to 100, heart rates from 1 to 300, temperatures, masses, a height, blood pressure, blood glucose. The ranges are the ones Health Connect documents as valid for its records, widened where Apple Health holds more, and [payload.md](payload.md#plausible-ranges) lists them. They are there to catch a wrong unit, such as an oxygen saturation of `0.97` or a weight in grams. The same rule holds as for an `enum`: a receiver logs a value outside its range and does not refuse the payload for it.

Changes are listed in [CHANGELOG.md](../CHANGELOG.md).

## Specification and app versions

Version 1.0 describes what the apps send from these versions on, until a later version of this specification lists a newer one:

| App | From version | `source` |
|---|---|---|
| [Life Dashboard for Android](https://github.com/owen282000/life-dashboard-companion-app) | 1.36.0 | `health_connect`, `screen_time` |
| [Life Dashboard for iPhone](https://github.com/owen282000/life-dashboard-companion-app-ios) | 1.15.0 | `healthkit_ios` |

Version 1.1 adds `body_mass_index` and `waist_circumference`, which the iPhone app sends from 1.16.0.

Version 1.2 adds four optional fields that no app sends yet: `method` on `heart_rate_variability`, `relation_to_meal` and `meal_type` on `blood_glucose`, and `body_position` and `measurement_location` on `blood_pressure`. It opens `source` to other senders and adds the rules listed under [Rules added in 1.2](#rules-added-in-12). The apps at the versions above meet S1 to S12.

The Life Dashboard receivers at that point are [Life Dashboard for Home Assistant](https://github.com/owen282000/life-dashboard-ha) 1.8.1 and the [Life Dashboard Stack](https://github.com/owen282000/life-dashboard-stack) 1.3.0. Both check the signature and respond with the statuses of [transport.md](transport.md#responses).

Older versions of the apps send a subset of 1.0. [platforms.md](platforms.md#older-app-versions) lists what they lack; a receiver that meets R5 handles them.

## Problems and changes

- This text describes the apps. Where it differs from what an app at a listed version sends, the text is wrong. Open an issue at <https://github.com/owen282000/life-dashboard-protocol/issues> with the app version and, when you can, the request body with the health values replaced. It is fixed in a patch version.
- A proposal for a field or a record type starts as an issue here. It enters the specification in a minor version, before an app sends it.
- A security problem in the signature, pairing or answers: report it in private, as [SECURITY.md](../SECURITY.md) describes, not in an issue.
- Every change to `spec/`, `schema/` or `vectors/` adds a line to [CHANGELOG.md](../CHANGELOG.md).

## References

- BCP 14: [RFC 2119](https://www.rfc-editor.org/rfc/rfc2119) and [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174), requirement keywords
- [RFC 2104](https://www.rfc-editor.org/rfc/rfc2104): HMAC
- [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259): JSON
- [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339): timestamps
- [RFC 9110](https://www.rfc-editor.org/rfc/rfc9110): HTTP semantics and status codes
- [RFC 3986](https://www.rfc-editor.org/rfc/rfc3986): URIs, for the pairing link
- [RFC 1918](https://www.rfc-editor.org/rfc/rfc1918), [RFC 4193](https://www.rfc-editor.org/rfc/rfc4193), [RFC 3927](https://www.rfc-editor.org/rfc/rfc3927), [RFC 4291](https://www.rfc-editor.org/rfc/rfc4291) and [RFC 6762](https://www.rfc-editor.org/rfc/rfc6762): private, unique local and link-local addresses and `.local` names, for the user's own network
- [Semantic Versioning 2.0.0](https://semver.org/)
- [JSON Schema draft-07](https://json-schema.org/draft-07)

## Licence

The text of the specification is licensed under [CC BY 4.0](../LICENSE-docs). The schema, the vectors and the code are licensed under [MIT](../LICENSE).
