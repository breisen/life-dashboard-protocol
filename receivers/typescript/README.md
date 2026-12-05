# TypeScript reference receiver

A minimal receiver for the Life Dashboard Protocol in one file, [receiver.ts](receiver.ts), for Node.js with no runtime dependencies (`node:http`, `node:crypto`). It keeps what it receives in memory, or in a JSON file with `--store`. It passes every case in [vectors/payloads.json](../../vectors/payloads.json), on status and on what it stores, and does the same as the [Python receiver](../python/): it refuses a body over 32 MB or without `Content-Length` before reading it, checks `X-Signature` over the raw body in constant time and answers `401` when it does not match, `400` for a body that is not JSON in UTF-8, is not an object, has the same name twice in one object or has a `protocol` of another major version, `200` without storing anything for a test ping, and otherwise stores what arrives by the rules in [vectors/README.md](../../vectors/README.md#the-rules-that-decide-what-wins).

It gives the same answer as the Python receiver to the same bytes, and holds the same afterwards. A byte order mark is skipped, and `"protocol": null` is read as no `protocol`. What `JSON.parse` takes by itself gets `400`: a number that fits no double (`1e400`, which it reads as `Infinity`), half a surrogate pair in a string (`"\ud800"`), the same name twice in one object, of which it keeps the last, and arrays and objects nested deeper than 64 levels, which are counted on the bytes before anything is parsed. A time is read by the one grammar of [payload.md](../../spec/payload.md#conventions), in `instant()`, not by `Date.parse`, and kept as whole nanoseconds in a `bigint`, so two times compare to the last digit. A payload is ordered by its effective time, its `timestamp` or the moment it arrived when the `timestamp` lies after that (R41); `Date.now()` counts in milliseconds, so a clock that gives the same reading twice is taken one step further. `sequence` is a whole number from 0 to 2^53 - 1, and anything else is a missing one. Every request gets a status, whatever its body holds; should storing ever fail, it is `500`, which the app tries again.

Slow and many connections are bounded by `LIMITS` in `receiver.ts`: 10 seconds for the request line and headers, 60 for the whole request, 10 without a byte, and 64 connections at once, after which Node closes a new one right away and the app tries again. Node handles every connection on one thread, so a slow client blocks nobody; the limits keep slow clients from filling the table of connections.

The answer is `{}` without an `X-Signature` header: it does not implement the optional [signed answer](../../spec/answers.md).

## Run

Node.js 22.18 or newer runs the TypeScript file directly, stripping the types:

```sh
cd receivers/typescript
export LIFE_DASHBOARD_SECRET="$(node -e 'console.log(require("node:crypto").randomBytes(32).toString("base64url"))')"
echo "$LIFE_DASHBOARD_SECRET"    # the app needs the same one
node receiver.ts --store store.json
```

Options: `--host` (default `0.0.0.0`), `--port` (default `8765`), `--store` (a JSON file, readable by you only; in memory without it). `--secret` works too, but other users of the machine can read it in the process list. A secret shorter than 16 characters is refused. `--state` prints what the store file holds as JSON and exits, for [check_receiver.py](../../vectors/README.md#what-the-receiver-stores). `--test-clock` is for that checker too: the receiver then takes its clock from the `X-Test-Clock` header of a request, which a [vector gives](../../vectors/README.md#the-receivers-clock). That header is not signed: never start a receiver that a phone sends to with it.

Then add `http://<this machine's address>:8765/` as a webhook address in the app, or pair by QR code as in [pairing.md](../../spec/pairing.md).

## Test

```sh
cd receivers/typescript
npm test
```

That runs `node --test receiver.test.ts`: for every case in `vectors/payloads.json` it starts the receiver on a free port, posts the requests with `fetch`, checks each status and compares the store with the case's `state`. It posts the few hundred bodies of [vectors/malformed.json](../../vectors/malformed.json) to one receiver that saves to a file, which answers every one with the status the file says and is still up afterwards. It also recomputes every valid signature, reads the same tables as the Python test (times with `instant()`, bodies with a name twice, tombstones against payloads), checks what is said about a `timestamp` ahead of the clock and about two installs on one address, and what the receiver does with its own clock, posts the requests of the integration's [answer vectors](../../vectors/answers/) to check that the statuses agree, checks the refusals before the body is read, reads a saved store back, also one of version 1.2, and holds stalled connections open as the Python tests do.

`npm ci && npm run typecheck` checks the types with `tsc --strict`. TypeScript and the Node.js types are the only packages, and only for that check.

## Left out

The same as the Python receiver: one install per receiver (`sequence` counts per install), no reconciling on `deletions_unavailable` or `window_complete`, no counting. The JSON file is written whole after every payload, which is fine for one phone and a test, not for years of heart rate. It is health data: keep it private.
