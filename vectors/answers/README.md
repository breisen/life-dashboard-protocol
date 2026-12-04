# Answer vectors

Test vectors for the optional [signed answer](../../spec/answers.md). Most receivers do not need them.

## Source

Copied unchanged from [life-dashboard-ha/protocol/vectors](https://github.com/owen282000/life-dashboard-ha/tree/main/protocol/vectors), where they are maintained:

| File | `version` | Source commit | SHA-256 |
|---|---|---|---|
| `exchanges.json` | 2 | [`bf03fa3`](https://github.com/owen282000/life-dashboard-ha/commit/bf03fa368677aeadf8cfcf27506240a01f59aa7d) (2026-11-29, integration 1.6.0; unchanged through 1.8.1) | `651e33cef9dc6e2fdacbc30da4339de286046dd84b6e7e534029c9dcdab5c5fb` |
| `answers.json` | 2 | [`bf03fa3`](https://github.com/owen282000/life-dashboard-ha/commit/bf03fa368677aeadf8cfcf27506240a01f59aa7d) (2026-11-29, integration 1.6.0; unchanged through 1.8.1) | `6af5d46c615d8d1c63b6547998743dda392668f0e313fb97fcd132790490f136` |

A change to the answer protocol starts in the integration's repository and raises `version` in both files there. Copy them here again, unchanged, and update this table and [SHA256SUMS](SHA256SUMS) (`sha256sum exchanges.json answers.json > SHA256SUMS`). CI checks the files against SHA256SUMS on every push, and once a week checks that the integration's copies are still these bytes.

## Reading them

Every body is a JSON string: the bytes on the wire are the UTF-8 encoding of that string. Take the string and encode it; never parse and write a body again before signing or checking it.

- **[exchanges.json](exchanges.json)**, for a receiver that answers. Per case: `secret`, `request.body`, `request.signature` (the request's `X-Signature`, or `null` when it is left out), and under `expect` the `status`, the `answer` text, its `answer_signature`, the `body` that is sent (the answer itself, or the signed body around it when `signed_body` is true) and `x_signature` (the header, over `body`). A refusal has a `status` and an empty `body`. `integration.version` and `integration.now` at the top are the version the answer names and the moment it is issued, so a receiver under test fixes its clock and version to those.
- **[answers.json](answers.json)**, for a phone that checks answers. Per case: `secret`, `request_signature`, `now` (the phone's clock), `response` (`status`, `content_type`, `headers`, `body`: what reached the phone), and under `expect` either `accept: true` with the `answer` text, or `accept: false` with a `reason` (`unsigned`, `signature`, `protocol`, `in_reply_to`, `issued_at`) and `update_integration`. `response_key.hex` at the top is `k` for the secret.

The request bodies here are input for the signatures, not examples of payloads: some carry fields the apps do not send in that place, such as `device` on an iOS payload, a record without `uuid`, or a `writeback` block without `ack` and `failed`. For the shape of a payload, use [payloads.json](../payloads.json).

Three cases in `exchanges.json` carry the older ping message, "Test ping from Life Dashboard Companion". The current apps send "Test ping from Life Dashboard"; the message is not part of any check.
