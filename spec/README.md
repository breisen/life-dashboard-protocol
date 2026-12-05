# Life Dashboard Protocol 1.3.0

Version 1.3.0, 2026-12-05. Changes follow [Versioning](#versioning).

> **This is `main`: the released version plus the draft of the next one.** The released specification is the text at the latest tag: the [latest release](https://github.com/owen282000/life-dashboard-protocol/releases/latest), today [1.3.0](https://github.com/owen282000/life-dashboard-protocol/tree/1.3.0/spec). What `main` adds to it is listed under [Rules in the draft of 1.4](#rules-in-the-draft-of-14) and binds nobody until a release carries it. Build against the tag; read `main` to see what is coming.

The Life Dashboard Protocol is how a phone sends its health data and screen time to a server of the user's choice. An app on the phone reads Health Connect (Android) or Apple Health (iOS), and on Android the phone's screen time, and posts what changed as JSON to an address the user entered. The request is signed with HMAC-SHA256 when the user set a secret. There is no service in between: the phone talks to the receiver directly.

This specification describes what the two Life Dashboard apps send, so that anyone can write a receiver for it, and it leads them: an app sends a field only after a version here describes it, and where an app sends something else than this text says, the app is wrong ([Problems and changes](#problems-and-changes)). It also says what another sender follows to send the same payloads: the [sender rules](#sender-must), a `source` value of its own ([payload.md](payload.md#the-source-field)) and a landing page of its own for [pairing](pairing.md#landing-pages). It covers the HTTP request only. The apps can also publish to an MQTT broker; those topics are not part of this specification.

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
| [exercise-types.md](exercise-types.md) | The canonical name of every exercise type, and what each sender puts in `type` and `name` for it |
| [security.md](security.md) | What the signature protects and what it does not, TLS, secrets, pairing links, health data at rest, replay |
| [pairing.md](pairing.md) | Optional: the pairing link and QR code that give the app a receiver's address and secret in one scan |
| [answers.md](answers.md) | Optional: a signed response from the receiver, which can carry measurements back to the phone |
| [payload.schema.json](../schema/payload.schema.json) | JSON Schema (draft-07) for every request body of both apps |
| [vectors/](../vectors/) | Test vectors: bodies, secrets, signatures, and what a receiver holds afterwards |
| [receivers/](../receivers/) | Reference receivers in Python and TypeScript |

## Terms

- **Sender**: the software that builds payloads and makes the requests. The Life Dashboard app for Android and the one for iOS are the first two; any other app or script that follows the [sender rules](#sender-must) is one too. "The app" and "the phone" in this specification mean the sender, and "the apps" the two Life Dashboard apps.
- **Install**: one installation of a sender on one phone. `sequence` counts per install, and each install sends to an address of its own (R32). A reinstall, the app's data cleared, or the same app on another phone is another install.
- **Receiver**: the software that takes the requests and holds what they carry. A Home Assistant integration, a script, your own backend. Software that checks a request and hands the payload on without holding anything is a **forwarder**, see [Receivers, forwarders and senders](#receivers-forwarders-and-senders).
- **Address**: the URL the user entered in the sender for one receiver. `https://`, or `http://` where S8 allows it. For a receiver, an address is also what says which install a request is from: each install gets a URL of its own, or a secret of its own on a shared URL (R32).
- **Private address**: an address whose host is an IP address in a private range (`10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`), a loopback address (`127.0.0.0/8`, `::1`), a link-local address (`169.254.0.0/16`, `fe80::/10`), an IPv6 unique local address (`fc00::/7`), or a name that ends in `.local`. R26 uses this term. It describes the address, not the network the phone is on: `192.168.1.20` exists on every home, hotel and office network.
- **Confirmed network**: a network the user told the sender it may send plain HTTP on for one address, such as the Wi-Fi network the phone was on when the address was set up. S13 uses this term.
- **Request**: one HTTP `POST` from a sender to an address. **Response**: the HTTP response to it.
- **Payload**: the JSON body of a request. Every request has one. A **Screen Time payload** has `source` `screen_time`; a payload with any other `source` is a **health payload**. The apps send `health_connect` (Android) and `healthkit_ios` (iOS), and another sender sends a value of its own, see [payload.md](payload.md#the-source-field).
- **Test ping**: a request with `"test": true` that proves the address and the secret work.
- **Heartbeat**: a health payload that carries a `writeback` block and nothing else to act on: no record arrays, no `daily_totals`, no `activity_rings`, no `deleted_records`, no `deletions_unavailable` and no `records_outside_window`. A payload with a `writeback` block and deletions is a deletion payload, not a heartbeat, and its deletions are applied. Today only the Android app sends heartbeats, see [payload.md](payload.md#test-ping-and-heartbeat).
- **Arrival time**: the receiver's clock at the moment a request arrived. At one address, of two requests the later one has the later arrival time, also when the clock gives the same reading twice. The one exception is a receiver whose own clock was set back: it takes the new reading (R41).
- **Effective time**: the earlier of a payload's `timestamp` and its arrival time. It is the time a receiver orders payloads by and keeps with what it stores (R41). A payload whose `timestamp` is missing or not a time (R40) has none.
- **Record type**: a top-level key of a payload whose value is an array of records, such as `steps`. The same word is the `type` in `deleted_records`.
- **Kind**: what a record or a payload is, as named by the value of one of its fields: the `stage` of a part of a night, the `type` of an exercise or of a segment, the top-level `source`. Such a field is open: a later minor version, or another sender, can send a value this version does not list. A value a receiver does not know is an **unknown kind**. It is no reason to refuse or drop anything (R4), and the record is kept as it arrived (R24). The fields the schema closes with an `enum` are listed under [The schema](#the-schema); a value outside one of those is logged, not refused.
- **Record**: one object in such an array: a steps interval, a weight, a night of sleep, or on Android one sample of a Health Connect record.
- **Session**: a record over a period that holds parts of its own: a night of `sleep` with its `stages`, or an `exercise` with its segments and laps.
- **Sync**: one run of the sender. It sends the records that are new or changed since the last one, in one or more payloads.
- **Backfill**: the user asking the app to send history again, in windows, see [behaviour.md](behaviour.md#backfill).
- **Bucket**: one value per time window that replaces the records of a series, see [payload.md](payload.md#buckets).
- **Answer**: the signed JSON object a receiver can put in a response, see [answers.md](answers.md). Optional.

## Conformance

MUST, MUST NOT, SHOULD, SHOULD NOT and MAY are requirements only when written in capitals, as described in BCP 14 ([RFC 2119](https://www.rfc-editor.org/rfc/rfc2119), [RFC 8174](https://www.rfc-editor.org/rfc/rfc8174)). They are used only where delivery or stored data depends on them. A sentence without one of these words explains a requirement or describes what the apps do; it is not a requirement by itself.

This section is the one list of requirements. The other documents explain them and refer to them by number; they do not add requirements of their own, except [pairing.md](pairing.md) and [answers.md](answers.md) for a receiver or a sender that implements those optional parts.

- A **conforming receiver** meets every rule under [Receiver: MUST](#receiver-must): R1 to R13, R25, R27, R29 to R33 and R38 to R43. How that is shown, and what a forwarder is held to, is under [Receivers, forwarders and senders](#receivers-forwarders-and-senders).
- A **conforming sender** meets every rule under [Sender: MUST](#sender-must): S1 to S12 and S18 to S20. The Life Dashboard apps at the versions under [Specification and app versions](#specification-and-app-versions) are the senders this version describes; a sender that is not one of them follows the same rules.
- Rules keep their number for good. A later version appends new ones after the highest number, so the numbers under a heading are not consecutive: R1 to R24 and S1 to S7 are from version 1.0, R25 to R37 and S8 to S17 from version 1.2 ([what that means for a 1.1 receiver](#rules-added-in-12)), R38 to R40, S18 and S19 from version 1.3 ([what that means for a 1.2 receiver](#rules-added-in-13)), and R41 to R43 and S20 from the draft of version 1.4 ([what that means for a 1.3 receiver](#rules-in-the-draft-of-14)).
- [transport.md](transport.md), [payload.md](payload.md), [behaviour.md](behaviour.md), this page and the table of [canonical names](exercise-types.md#canonical-names) in exercise-types.md are normative. [security.md](security.md) is normative only where it repeats a rule of this list with its number, and informative everywhere else; its first section says so. [platforms.md](platforms.md), the rest of [exercise-types.md](exercise-types.md), the examples, the descriptions in the schema and the reference receivers are informative. Where an informative part disagrees with a normative one, the normative one decides and the difference is an error to report.
- What a receiver does with the bytes of a body is written down in one place, the parsing contract: the table under [Parsing the body](transport.md#parsing-the-body). R29, R30, R39 and R42 are its rules, S10, S18 and S20 the sender's side of it, and [malformed.json](../vectors/README.md#bodies-no-sender-writes) its test input.

### Receiver: MUST

- **R1** When it has a secret, a receiver MUST verify `X-Signature` over the raw body bytes as they arrived, before it parses or uses anything from the body. [How](transport.md#signature)
- **R2** It MUST compare `sha256=` followed by the lowercase hex with the whole header value, in constant time. A missing header, a header without the `sha256=` prefix and any other difference are a mismatch. [How](transport.md#signature)
- **R3** It MUST respond to a mismatch with `401` (`403` has the same effect on the phone) and use nothing from that body. [Why](transport.md#responses)
- **R4** It MUST ignore fields it does not know, at every level of the payload, and record types (top-level keys) it does not know. It MUST NOT reject a payload, or drop the rest of it, because of a value it does not know in a field that names a [kind](#terms), such as a sleep `stage`, an exercise `type` or the top-level `source`.
- **R5** It MUST NOT rely on an optional field being present, on a field being absent, or on the order of keys.
- **R6** It MUST NOT store records, days or deletions from a test ping or a heartbeat. A heartbeat is what [Terms](#terms) defines, and nothing else: a payload with a `writeback` block that also carries deletions is applied. [More](transport.md#test-ping)
- **R7** A receiver that stores records MUST key them on `uuid` per record type, so that a record that arrives again replaces the stored copy. [More](behaviour.md#records-and-uuid)
- **R8** A receiver that stores records MUST apply `deleted_records`, before the records of the same payload, including the `<record id>#` rule for Android per-sample types. [More](behaviour.md#deletions)
- **R9** It MUST NOT drop stored records because of a backfill payload with `"window_complete": false`, and MUST NOT drop records of a type the backfill window did not read. [More](behaviour.md#backfill)
- **R10** A receiver that stores [buckets](payload.md#buckets) MUST NOT apply the same payload twice. [More](behaviour.md#buckets)
- **R11** It MUST NOT read a body whose `protocol` has a major version other than `1` as a 1.x payload. It MUST accept a body whose `protocol` has major version `1`. [More](#a-later-major-version)
- **R12** A receiver that does not implement the [signed answer](answers.md) MUST NOT put an `X-Signature` header on a response, MUST NOT put a `life_dashboard_signed` key in a response body, and MUST NOT put a `life_dashboard` object with a `signed_body` key in it. [Why](transport.md#test-ping)
- **R13** It MUST NOT reject a payload because its `timestamp` is old. Payloads from the outbox and from a backfill are legitimately old. [More](security.md#replay)
- **R25** A receiver that keeps tombstones (R18) MUST keep with each the [effective time](#terms) of the payload that deleted the record (R41), and MUST keep a tombstone at least as long as it keeps records of that type. Where a tombstone and an arriving payload both carry a `sequence` of the current install, `sequence` MUST decide and the two times MUST NOT be compared: a record in a payload with a higher `sequence` than the tombstone's is stored again. Where the two cannot be compared by `sequence`, because they come from different installs (R19, R38) or one of them has none, it MUST NOT store a record with that `uuid` again from a payload whose effective time is earlier than the tombstone's, or the same as the tombstone's while the tombstone came from the current install and the payload from an earlier one. [More](behaviour.md#tombstones)
- **R27** A receiver, a pairing flow or anything else that generates a secret for the user MUST take at least 32 bytes from a cryptographically secure random generator and write them without losing entropy, such as 64 hex characters. [More](security.md#secrets)
- **R29** It MUST parse the body as JSON in UTF-8, as [RFC 8259](https://www.rfc-editor.org/rfc/rfc8259) defines it, and MUST NOT store anything from a body that is not: one with bytes that are not UTF-8, with a token JSON does not have, such as `NaN` or `Infinity`, with a string that is not valid Unicode, such as the lone surrogate `"\ud800"`, or with a number that no finite IEEE 754 double holds, such as `1e400`. It SHOULD respond to such a body with `400`. [More](transport.md#parsing-the-body)
- **R30** It MUST read `"protocol": null` as a body without `protocol`, so as 1.x. [More](transport.md#parsing-the-body)
- **R31** It MUST NOT read a missing `sequence` as `0`, and MUST NOT drop a payload as a whole because it has no `sequence` or a lower one than a payload it applied before: a late payload holds records that no later payload repeats. It MUST read a `sequence` that is not a whole number from 0 to 9007199254740991 (2^53 - 1) as a missing one. [More](behaviour.md#sequence-and-ordering)
- **R32** A receiver that uses `sequence` MUST give each install an address of its own: a URL of its own, such as a path or a webhook id, or a secret of its own on a shared URL, so that a request says which install sent it. It MUST compare `sequence` only between payloads that arrived at one such address, and MUST keep what it holds about it (the numbers it applied, the `sequence` and effective time of stored records, days and buckets, the tombstones, the installs it recognised and the start of the current one) per address. One install can take the place of another at an address (R19); two that send to it side by side are a wrong setup (R43). A receiver that is meant to take several installs at one address MUST NOT use `sequence`, and SHOULD say so in its documentation. [More](behaviour.md#one-install-per-address)
- **R33** A receiver that stores [buckets](payload.md#buckets) MUST key them on the record type and `bucket_start`, MUST replace what it holds for a window when a bucket for it arrives with `"complete": true`, and MUST combine a bucket without `complete` with what it holds. R17 and R38 say when a window that came from a newer payload stays as it is instead. [More](behaviour.md#buckets)
- **R38** A receiver that lets `sequence` settle conflicts (R17 to R19) MUST keep with every stored record, day and bucket the [effective time](#terms) of the payload it came from (R41), as R25 asks for a tombstone, and whether that payload was of the current install. A payload with a `sequence` whose effective time is not later than the start of the current install, other than the payload that install was recognised by (R19), comes from an earlier install, and its `sequence` MUST NOT be compared with anything. Such a payload MUST NOT replace or add to a stored record, day or bucket, and its deletions MUST NOT remove a stored record, that came from a payload with a later effective time, or from a payload of the current install with the same effective time. It replaces what came from a payload with an earlier effective time, and with the same one when that payload was of an earlier install or had no `sequence`. [More](behaviour.md#a-payload-of-an-earlier-install)
- **R39** It MUST respond to every request whose body it read with an HTTP status: no body, whatever it holds, may end the connection without one or stop the receiver. It MUST NOT store anything from a body whose arrays and objects are nested deeper than 64 levels, the top-level object counted as the first, and SHOULD respond to it with `400`. [More](transport.md#parsing-the-body)
- **R40** A receiver that compares times (R19, R21, R25, R38, R41) MUST read each one by the grammar of [payload.md](payload.md#times), with `Z` or with an offset, and MUST compare the instants, to the last digit of the fraction. It MUST read a time that does not match the grammar as a missing one, and MUST NOT reject the payload for it. [More](payload.md#times)
- **R41** A receiver that orders payloads by time (R19, R21, R25, R38) MUST use the [effective time](#terms) of a payload wherever it would use its `timestamp`: the earlier of that `timestamp` and the receiver's own clock when the request arrived. It MUST keep the effective time, not the `timestamp` as written, with what it stores and as the start of an install. Of two requests at one address the later one MUST have the later arrival time: a receiver whose clock gives the same reading twice, or a slightly earlier one, takes the previous arrival time plus the smallest step. When its clock was set back by more than that, it takes the new reading, and no arrival time it kept counts as later than now. It MUST NOT reject a payload because its `timestamp` is later than its own clock, and SHOULD log one that is more than 10 minutes later. [More](behaviour.md#effective-time)
- **R42** It MUST NOT store anything from a body in which an object, at any level, has the same member name twice, and SHOULD respond to such a body with `400`. Two names are the same when they are the same code points after their escapes are read: `"a"` and `"\u0061"` are one name. [More](transport.md#parsing-the-body)
- **R43** A receiver that recognises new installs (R19) MUST NOT stay silent when two installs keep sending to one address in turn, so that what it holds for a day changes back and forth with every sync: it MUST say so, in its log or where it shows the address to the user. Of two versions that came from different installs it SHOULD keep the one with the later effective time, as R38 orders them. [More](behaviour.md#two-installs-on-one-address)

### Receiver: SHOULD

- **R14** It SHOULD respond with `2xx` within a few seconds, and keep the raw body before it responds when losing a payload matters. [More](transport.md#timeouts)
- **R15** It SHOULD require a secret, and SHOULD use a generated one. [More](security.md#secrets)
- **R16** It SHOULD respond with `400` to a body whose `protocol` has a major version other than `1`, so that the user sees a failure. [More](#a-later-major-version)
- **R17** It SHOULD let `sequence` settle conflicts: skip a payload it already applied, apply a late payload's records, and keep a record or a day, or let a bucket with `"complete": true` replace a stored window, unless the stored one came from a payload with a higher `sequence`. [More](behaviour.md#sequence-and-ordering)
- **R18** It SHOULD keep deletions as tombstones, so that a late payload does not bring a deleted record back. [More](behaviour.md#tombstones)
- **R19** It SHOULD recognise a new install and stop comparing its `sequence` numbers with the old install's. [More](behaviour.md#a-new-install)
- **R20** It SHOULD merge `daily_totals` per field, keeping a stored field that a newer day leaves out. [More](behaviour.md#daily-totals)
- **R21** A receiver that stores iOS sleep sessions or menstruation periods SHOULD replace a stored one from the same record `source` that overlaps an arriving one in time, unless the stored one came from a payload with a higher `sequence`. [More](behaviour.md#sleep)
- **R22** It SHOULD take totals per day from `daily_totals`, not from adding up records, and SHOULD count each moment of a night once. [More](behaviour.md#daily-totals)
- **R23** It SHOULD accept at least 10 MB per request, and bound and time the read of the body before the signature check. [More](transport.md#size-and-batching)
- **R24** It SHOULD keep a record whose [kind](#terms) it does not know, and treat it as an unknown kind.
- **R26** It SHOULD be reachable over `https://`. It SHOULD give out a plain `http://` address, in a pairing code or in its instructions, only when that address is a [private address](#terms). [More](security.md#tls-and-plain-http)
- **R28** A receiver that stores `heart_rate_variability` SHOULD NOT put RMSSD and SDNN values into one series. The method of a record or a bucket is its `method`; without one it is RMSSD when the payload's `source` is `health_connect`, SDNN when it is `healthkit_ios`, and unknown for any other `source`. [More](payload.md#heart-rate-variability)
- **R34** A receiver that stores records SHOULD keep a stored `exercise` record's `kcal` or `meters` when a newer copy of the same `uuid` leaves that field out, and SHOULD keep a stored Screen Time day's `slots` and `slot_minutes` when that day arrives again without the `slots` key. [More](behaviour.md#records-and-uuid)
- **R35** A receiver that stores sleep sessions SHOULD apply a `sleep` deletion whose `uuid` is that of a stage (`stages[].uuid`) by taking that stage out of the stored session that holds it, and SHOULD drop the session when no stage is left. [More](behaviour.md#sleep)
- **R36** It SHOULD keep the payload's `source` with what it stores, so that data from different senders can be told apart. [More](payload.md#the-source-field)
- **R37** A receiver that assigns a record to a local day SHOULD use the record's own offset (`metadata.zone_offset`, `metadata.start_zone_offset`) when it is present and the payload's `timezone` otherwise, never the UTC date, and SHOULD take a `daily_totals` day under the `date` the sender gave it. [More](payload.md#which-day-a-record-belongs-to)

A receiver MAY ignore `_diagnostics`, `records_outside_window`, `metadata`, `writeback`, `timezone` and any record type it has no use for. It MAY respond with `400` to a signed body that is not a JSON object, MAY skip one UTF-8 byte order mark at the start of a body before it parses it ([transport.md](transport.md#parsing-the-body)), MAY reconcile deletions from a complete backfill window as [behaviour.md](behaviour.md#backfill) describes, and MAY skip a late bucket without `complete` that a newer `complete` bucket already counted ([behaviour.md](behaviour.md#buckets)).

### Sender: MUST

- **S1** A sender MUST make a `POST` whose body is one JSON object in UTF-8 ([RFC 8259](https://www.rfc-editor.org/rfc/rfc8259)), with `Content-Type` `application/json`.
- **S2** With a secret, it MUST send `X-Signature: sha256=<hex>`: the lowercase hex of HMAC-SHA256 over the exact bytes of the body, with the UTF-8 bytes of the secret as the key.
- **S3** It MUST give every record, except `activity_rings` and buckets, a `uuid` that stays the same every time that record is sent.
- **S4** It MUST send `sequence` on sync, deletion, backfill and Screen Time payloads: a counter per install that goes up with every payload built, taken when the payload is built and kept while it waits to be sent again. It is a whole number from 0 to 9007199254740991 (2^53 - 1), written in digits only.
- **S5** It MUST write every time in the one form [payload.md](payload.md#times) gives, a subset of [RFC 3339](https://www.rfc-editor.org/rfc/rfc3339), as an instant in UTC with `Z`. The one exception is `slots[].start` in a Screen Time payload, which carries the phone's offset.
- **S6** A body of a 1.x version MUST either leave `protocol` out or carry a `protocol` with major version `1`. A body of any later major version MUST carry `protocol`.
- **S7** A test ping MUST carry `"test": true` and no records.
- **S8** A sender MUST NOT turn an `https://` address into `http://`, by itself or by following a redirect. It MUST send plain HTTP only to an address the user entered or confirmed as `http://`. [More](security.md#tls-and-plain-http)
- **S9** A sender that generates a secret MUST generate it as R27 says.
- **S10** A body MUST NOT start with a byte order mark and MUST NOT hold a token JSON does not have, such as `NaN` or `Infinity`, a string that is not valid Unicode, or a number that no finite double holds: a field without a finite value is left out. [More](transport.md#parsing-the-body)
- **S11** `source` MUST be `screen_time` on a Screen Time payload and on no other. A sender that is not a Life Dashboard app MUST NOT send `health_connect` or `healthkit_ios`; it MUST send a value of its own that matches `^[a-z][a-z0-9_.-]{1,63}$`, the same one on every payload. [More](payload.md#the-source-field)
- **S12** A sender whose `source` is not `health_connect` or `healthkit_ios` MUST send `method` on every `heart_rate_variability` record and bucket. [More](payload.md#heart-rate-variability)
- **S18** A body MUST NOT nest arrays and objects deeper than 32 levels, the top-level object counted as the first. [More](transport.md#parsing-the-body)
- **S19** A sender whose `source` is not `health_connect` or `healthkit_ios` MUST send, as the `type` of an `exercise` and of a `planned_exercise`, a canonical name from [exercise-types.md](exercise-types.md#canonical-names), and `other_workout` when none fits. It MAY add a value of its own under a key it controls. [More](exercise-types.md#a-value-of-your-own)
- **S20** A body MUST NOT hold an object with the same member name twice, at any level. [More](transport.md#parsing-the-body)

### Sender: SHOULD

- **S13** A sender SHOULD send plain HTTP only while the phone is on a [confirmed network](#terms) for that address, and hold its deliveries on every other network. A sender that sends plain HTTP on any network SHOULD warn the user, when the address is added, that everyone on a network the phone joins can read what it sends and answer in the receiver's place. [More](security.md#tls-and-plain-http)
- **S14** A sender SHOULD warn when the user enters a secret shorter than 32 characters. It still accepts the secret: receivers with a short one exist. [More](security.md#secrets)
- **S15** A sender SHOULD let the user choose per address which record types go there, and SHOULD ask before it sends cycle tracking types to an address that did not get them before. [More](security.md#what-each-address-gets)
- **S16** A sender that is not a Life Dashboard app SHOULD start its `source` with a name it controls, such as a reversed domain name: `com.example.healthapp`. [More](payload.md#the-source-field)
- **S17** A sender SHOULD send `method` on every `heart_rate_variability` record and bucket. The apps do not yet, which is why R28 reads their `source`. [More](payload.md#heart-rate-variability)

### Receivers, forwarders and senders

This is the one definition of what conforms and of how that is shown. [GOVERNANCE.md](../GOVERNANCE.md#the-name) and the badge refer to it and add nothing.

- **A receiver** holds what the payloads carry: records, days, buckets, or a part of them. It conforms when it meets every rule under [Receiver: MUST](#receiver-must). The `must` cases of the [vectors](../vectors/) show it: every response has the expected status, and after each case the receiver holds that case's `state`. [check_receiver.py](../vectors/README.md#check-your-receiver-in-ci) checks both when it is given a `--state-command`, and its result says whether it checked status only or status and storage. Status only does not show conformance: most cases differ in what is held afterwards, not in the status. A receiver that keeps less than a payload carries, say no days or no buckets, is held to the part of `state` it keeps. Every rule about reading a body is a MUST (R29, R30, R39, R42), so every case that tests one is a `must` case, the bodies of [malformed.json](../vectors/README.md#bodies-no-sender-writes) included. At that level such a case checks what the MUST asks: the request gets a response, and nothing from the body is held afterwards. The exact `400` is the SHOULD of the same rule, and is checked from the level `should` on. A receiver that hands the bytes to a JSON parser with its defaults stores `NaN`, a number beyond a double, half a surrogate pair or one of two values under the same name: it fails those cases, and does not conform.
- **A forwarder** checks the signature, responds, and hands the verified payload to something else. It holds nothing itself: the Node-RED flow and the n8n workflow under [examples/](../examples/) are forwarders. The rules about the request and the response bind it: R1 to R5, R11 to R13, R29, R30, R39 and R42. The rules about what is held (R6 to R10, R25, R31 to R33, R38, R40, R41 and R43) fall to whatever it hands the payload to. A forwarder passes the checker on status only, which shows the first group and nothing about the second. It is not a conforming receiver and does not say that it is one: it says that it is a forwarder. A forwarder together with the store behind it is a receiver, and conforms when the two pass the `must` cases with their state.
- **A sender** conforms when it meets every rule under [Sender: MUST](#sender-must). [check_sender.py](../vectors/README.md#check-your-sender) reports no `fail` for its requests, every body validates against the [schema](../schema/payload.schema.json), and the sender's own tests cover what one request cannot show: that a `uuid` stays the same (S3), that `sequence` only goes up (S4) and how a secret is made (S9).

This project does not certify implementations. What a conforming implementation may say about itself is in [GOVERNANCE.md](../GOVERNANCE.md#the-name).

## Versioning

The specification has a version of its own, `MAJOR.MINOR.PATCH`, as in [Semantic Versioning 2.0.0](https://semver.org/). It is not the version of an app. The first two numbers name the wire format and its rules: what a conforming sender writes and what a conforming receiver does with it. The third number never changes those: an implementation that conforms to 1.3.0 conforms to every 1.3.x without a change.

- **Patch** (1.0.x): the same rules, written down better. Wording and examples. A correction of a text that was unclear or contradicted itself, which keeps the reading that the vectors and the reference receivers already followed. A correction of an informative part, such as [platforms.md](platforms.md), that described an app wrongly. And a correction of a table, the schema or a vector that said something else than the normative text: such a correction changes the file, not what conforms. A patch version adds no rule, no field and no value, and takes none away.
- **Minor** (1.x.0): additions a receiver for an earlier 1.x keeps working with. A new optional field. A new record type, which is a new top-level key. A new value of a field that names a kind, such as a sleep `stage`, an exercise `type` or the top-level `source`. R4 is what makes these safe.
- **Major** (x.0.0): anything a receiver for the previous version can break on. A field or record type removed or renamed, a type or unit changed, a field that keeps its name and changes its meaning, a change to the signature. Also a requirement that is tightened so that an implementation that conformed no longer does, outside the cases under [Requirements in a minor version](#requirements-in-a-minor-version).

What the version covers: the request (method, headers, signature), the fields in [payload.md](payload.md), the rules in [behaviour.md](behaviour.md), what each response status does to the queue in [transport.md](transport.md#responses), the pairing link and the signed answer. A change in what the sender does with a status, such as a status that starts to lose data where it kept it, is a major version; a change that keeps more data is a minor one.

Not covered, and free to change in any version: the contents of `_diagnostics`, the text of a test ping's `message`, text the apps show the user, and the sender's limits (records per payload, payloads per sync, queue size, timeouts, number of retries). A receiver cannot depend on those.

The pairing link (`v`), the readings protocol (`writeback.protocol`), the signed body (`life_dashboard_signed`) and the answer key label (`life-dashboard-response-v1`) each carry a number of their own. A new value of one of them is a major version of this specification, unless the old value keeps working next to it.

A field reaches the wire only after a released version of this specification describes it: an addition is a minor version here first, and then an app release. Both apps check this in CI against the schema of a release. That is the policy of this project; [CONTRIBUTING.md](../CONTRIBUTING.md) says how a change flows.

### Requirements in a minor version

A minor version does not make a receiver of an earlier 1.x misread a payload. It adds a requirement, or sharpens one, only in one of these cases:

1. **Already met.** Every implementation that conformed to the version before already meets it, as far as this project knows them: the Life Dashboard apps and receivers at the listed versions and the projects in [ADOPTERS.md](../ADOPTERS.md). The requirement writes down what they do.
2. **New and optional.** It is about a field, a value or an optional part that the same version adds, so nothing that exists is bound by it.
3. **A security fix.** It closes a way for a request to expose data, to damage what a receiver holds or to stop a receiver. Then the changelog says that it is one, and who has to change something.

Tightening a requirement in any other case, so that an implementation that conformed stops conforming, is a major version.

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

R27 tightened a requirement: [pairing.md](pairing.md#the-secret) asked for 128 bits in 1.0 and 1.1, R27 asks for 32 bytes. That is a security fix in the sense of [Requirements in a minor version](#requirements-in-a-minor-version). It binds whatever generates a secret from 1.2 on, and nothing else: a secret that was generated before stays valid, no receiver has to refuse one, and the Life Dashboard receivers already made 32 bytes.

### Rules added in 1.3

Version 1.3 adds R38 to R40, S18 and S19, and sharpens R29, R31, R32, S4, S5, S8, S10, S12, S13 and S17. No field changes its meaning and no payload of the apps changes. Each change falls under one of the cases of [Requirements in a minor version](#requirements-in-a-minor-version):

| Rule | New in 1.3 | Why a minor version may ask it |
|---|---|---|
| R38 | The `timestamp` kept with every stored record and day. It decides against a payload of an earlier install, as R25 does for a tombstone | A security fix. After a new install, a payload of the old install that arrived late, or was sent again from a captured request, replaced newer records and day totals. It binds a receiver that lets `sequence` settle conflicts |
| R40, S5 | One grammar for every time, and instants compared to the last digit | Part of the same fix: receivers that read a `timestamp` differently order the same payloads differently. The apps already write this form |
| R29, R39 | A string that is not valid Unicode, a number no double holds, nesting deeper than 64 levels: nothing stored, `400`. Every request gets a response | A security fix. Such a body made a receiver drop the connection, stop, or store a value that no database or chart reads. No conforming sender writes one |
| R31, S4 | `sequence` is a whole number from 0 to 2^53 - 1; anything else reads as missing | Already met: the apps count far below the bound, and the reference receivers already read a value from 2^53 on as missing |
| S10, S18 | No string that is not valid Unicode and no number beyond a double in a body, and at most 32 levels of nesting | Already met: the apps write neither, and their deepest body has 9 levels |
| R32 | `sequence` is kept per address, and each phone has an address of its own | Already met by a receiver that met R32 as it was: nothing else in a request says which phone sent it |
| S8, S13, R26 | Plain HTTP goes only to an address the user entered or confirmed as `http://`, and SHOULD stay on a network the user confirmed. An address does not prove a network | S8 is already met by both apps. S13 and R26 are SHOULDs |
| S19 | Canonical names for the `type` of an exercise from a sender with a `source` of its own | Already met, in that it binds only such a sender and none is known: version 1.2 opened `source` to them, and [ADOPTERS.md](../ADOPTERS.md) lists no sender yet |
| R28, S12, S17 | `method` on a bucket of `heart_rate_variability` | New and optional: the field is added by this version |

A receiver that conformed to 1.2 reads every 1.3 payload as before. It conforms to 1.3 once it also meets R38 to R40 and the wider R29, R31 and R32. The Life Dashboard apps conform to 1.3 as they are. A sender with a `source` of its own also meets S19, and checks what it writes against S18 and the sharper S4, S5 and S10.

### Rules in the draft of 1.4

This section describes the draft on `main`. It is not released, and until it is, 1.3.0 is the specification.

The draft adds R41 to R43 and S20, and rewords R17, R25, R32, R33, R38 and R40. No field is added, no field changes its meaning and no payload of the apps changes. Each change falls under one of the cases of [Requirements in a minor version](#requirements-in-a-minor-version):

| Rule | New in the draft | Why a minor version may ask it |
|---|---|---|
| R41, with R19, R25 and R38 | A receiver orders by the effective time, the earlier of a payload's `timestamp` and its own clock at arrival, and keeps that with what it stores. A `timestamp` in the future is applied and logged | A security fix. One payload with a `timestamp` in the future, from a phone with a wrong clock, was taken for a new install that began in the future. From then on the receiver refused every day total, edit and deletion of the real install, and nothing a phone could send repaired it. It binds a receiver that lets `sequence` settle conflicts or keeps tombstones |
| R25 | Between a tombstone and a payload of the same install `sequence` decides, and no time. Version 1.3 let a receiver also keep a record deleted when the `timestamp` said the payload was older | Part of the same fix: after the phone's clock was set back, a record that was deleted and written again stayed deleted |
| R38 | A payload with the same effective time as the start of the current install counts as one of an earlier install, and of two versions with the same effective time the one from the current install stays | Part of the same fix. iOS writes whole seconds, so the last payload of one install and the first of the next can carry the same `timestamp`, and by `sequence` the old one won |
| R17, R33, R38 | A window of buckets is ordered like a record and a day: a bucket with `complete` does not replace a window that came from a newer payload, and a bucket of an earlier install is not added to one | Part of the same fix: a late payload of an earlier install, or a captured one sent again, put an old total back over a newer window |
| R43, R32 | Two installs that send to one address in turn are a wrong setup, and a receiver says so. R32 reads "each install" where it read "each phone" | R32: already met, it is the same requirement in the word the rest of the text uses. R43 is a fix for a way requests damage what a receiver holds without anyone seeing it: each sync of one install replaced the day totals of the other. It asks for a message, and binds a receiver that recognises new installs |
| R42, S20 | A body with the same member name twice in one object: nothing stored, and `400` as for the other bodies of the parsing contract. A sender never writes one | A security fix. One parser keeps the first value of such a name and another the last, so a forwarder and the store behind it, or two receivers, read one signed body as two different payloads: `"test": true` for the one and `"test": false` for the other. No conforming sender writes one: both apps build a body from a map, which cannot hold a name twice. A receiver whose parser keeps one of the two values, as most do by default, has to change |
| R29, R39 | No new requirement. Their cases in the vectors are `must` cases now, where they were `should` cases because of the `400`: at `must` a case checks that nothing is stored, and the `400` from `should` on | Already met by every receiver that met R29 and R39: the rules did not change, the vectors did. A receiver that passed the `must` cases with a parser that takes `NaN` no longer does |
| R19 | A new install is one whose first payload is later than the moment the payload with the highest `sequence` arrived, on the receiver's clock. Version 1.3 compared the two timestamps | A SHOULD, sharpened. After the phone's clock was set back, a late payload was taken for a new install |
| S19 | The table of canonical exercise names is corrected in three places, see [exercise-types.md](exercise-types.md#what-130-had-differently) | It binds only a sender with a `source` of its own, and [ADOPTERS.md](../ADOPTERS.md) lists none |

A receiver that conformed to 1.3 reads every payload as before. It conforms to the draft once it keeps effective times instead of timestamps (R41), follows the reworded R25, R33 and R38, stores nothing from a body with a name that stands twice (R42), and says so when two installs share an address (R43). The Life Dashboard apps conform as they are: S20 writes down what their JSON writers already do.

### A later major version

A 1.x body does not have to say its version: the apps at the versions below send no `protocol` field, and a body without one is protocol 1.x.

A body of a later major version carries `"protocol": "<major>.<minor>"`, a string such as `"2.0"` (S6). A receiver that sees a `protocol` whose major is not `1` does not read the body as 1.x (R11) and responds with `400` (R16), so that the user sees the failure in the app. A `protocol` with major `1`, such as `"1.1"`, is reserved for later minor use and is accepted (R11).

### The schema

The schema follows the same rule: its objects accept properties it does not name. Use it in tests and tools. A receiver that checks live traffic against it SHOULD log a failure and not refuse the payload for it: a later minor version can add a value that an `enum` of this version does not list, and a payload refused with `400` or `422` is dropped by the phone after a week. The fields the schema closes with an `enum` are `flow`, `result`, `appearance`, `sensation`, `protection_used`, `meal_type`, `relation_to_meal`, `body_position`, `measurement_location`, `method`, `phase`, `classification`, `recording_method`, `device.type`, the values of `_resolutions` and `app_filter`. A sleep `stage`, an exercise `type` and, from 1.2, the top-level `source` are not closed: `source` has a pattern.

From 1.2 the schema also gives a plausible range to values that have one, with `minimum`, `maximum` and `exclusiveMinimum`: percentages from 0 to 100, heart rates from 1 to 300, temperatures, masses, a height, blood pressure, blood glucose. The ranges are the ones Health Connect documents as valid for its records, widened where Apple Health holds more, and [payload.md](payload.md#plausible-ranges) lists them. They are there to catch a wrong unit, such as an oxygen saturation of `0.97` or a weight in grams. The same rule holds as for an `enum`: a receiver logs a value outside its range and does not refuse the payload for it.

From 1.3 the schema bounds `sequence` to S4's range and knows `method` on a bucket of `heart_rate_variability`. Its `"format": "date-time"` checks a time as RFC 3339, which is the grammar of [payload.md](payload.md#times) with one difference: the format lets a fraction have more than 9 digits and the grammar does not. [check_sender.py](../vectors/README.md#check-your-sender) checks the grammar itself.

The schema cannot see a member name that stands twice in one object (R42, S20): a JSON parser has already dropped one of the two values before a validator gets the body. That check is made on the bytes, before or while parsing, see [transport.md](transport.md#parsing-the-body).

Changes are listed in [CHANGELOG.md](../CHANGELOG.md).

## Specification and app versions

Version 1.0 describes what the apps send from these versions on, until a later version of this specification lists a newer one:

| App | From version | `source` |
|---|---|---|
| [Life Dashboard for Android](https://github.com/owen282000/life-dashboard-companion-app) | 1.36.0 | `health_connect`, `screen_time` |
| [Life Dashboard for iPhone](https://github.com/owen282000/life-dashboard-companion-app-ios) | 1.15.0 | `healthkit_ios` |

Version 1.1 adds `body_mass_index` and `waist_circumference`, which the iPhone app sends from 1.16.0.

Version 1.2 adds four optional fields that no app sends yet: `method` on `heart_rate_variability`, `relation_to_meal` and `meal_type` on `blood_glucose`, and `body_position` and `measurement_location` on `blood_pressure`. It opens `source` to other senders and adds the rules listed under [Rules added in 1.2](#rules-added-in-12). The apps at the versions above meet S1 to S12.

Version 1.3 adds one optional field that no app sends yet, `method` on a bucket of `heart_rate_variability`, and the rules listed under [Rules added in 1.3](#rules-added-in-13). No payload of the apps changes. The apps at the versions above meet S1 to S12 and S18; S19 does not bind them, and [exercise-types.md](exercise-types.md) says how their exercise types read as canonical names.

The draft of version 1.4 adds no field. The apps at the versions above meet S20 as they are, and the rules it adds are for receivers, see [Rules in the draft of 1.4](#rules-in-the-draft-of-14).

The Life Dashboard receivers at that point are [Life Dashboard for Home Assistant](https://github.com/owen282000/life-dashboard-ha) 1.8.1 and the [Life Dashboard Stack](https://github.com/owen282000/life-dashboard-stack) 1.3.0. Both check the signature and respond with the statuses of [transport.md](transport.md#responses).

Older versions of the apps send a subset of 1.0. [platforms.md](platforms.md#older-app-versions) lists what they lack; a receiver that meets R5 handles them.

## Problems and changes

- The specification leads. Where an app at a listed version sends something else than this text says, that is a bug in the app: report it with the form [A sender or receiver disagrees with the specification](https://github.com/owen282000/life-dashboard-protocol/issues/new?template=disagreement.yml), with the app version and, when you can, the request body with the health values replaced. The app is fixed, not the text.
- The exception is a text that is unclear or contradicts itself. That is an error here: report it with the form [Specification problem](https://github.com/owen282000/life-dashboard-protocol/issues/new?template=specification.yml). It is fixed in a patch version.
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
- [RFC 1918](https://www.rfc-editor.org/rfc/rfc1918), [RFC 4193](https://www.rfc-editor.org/rfc/rfc4193), [RFC 3927](https://www.rfc-editor.org/rfc/rfc3927), [RFC 4291](https://www.rfc-editor.org/rfc/rfc4291) and [RFC 6762](https://www.rfc-editor.org/rfc/rfc6762): private, unique local and link-local addresses and `.local` names, for private addresses
- [Semantic Versioning 2.0.0](https://semver.org/)
- [JSON Schema draft-07](https://json-schema.org/draft-07)

## Licence

The text of the specification is licensed under [CC BY 4.0](../LICENSE-docs). The schema, the vectors and the code are licensed under [MIT](../LICENSE).
