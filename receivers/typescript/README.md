# TypeScript reference receiver

A minimal receiver for the Life Dashboard Protocol in one file, [receiver.ts](receiver.ts), for Node.js with no runtime dependencies (`node:http`, `node:crypto`). It keeps what it receives in memory, or in a JSON file with `--store`. It passes every case in [vectors/payloads.json](../../vectors/payloads.json) and does the same as the [Python receiver](../python/): it refuses a body over 32 MB or without `Content-Length` before reading it, checks `X-Signature` over the raw body in constant time and answers `401` when it does not match, `400` for a body that is not a JSON object or has a `protocol` of another major version, `200` without storing anything for a test ping, and otherwise stores what arrives by the rules in [vectors/README.md](../../vectors/README.md#the-rules-that-decide-what-wins).

The answer is `{}` without an `X-Signature` header: it does not implement the optional [signed answer](../../spec/answers.md).

## Run

Node.js 22.18 or newer runs the TypeScript file directly, stripping the types:

```sh
cd receivers/typescript
export LIFE_DASHBOARD_SECRET="$(node -e 'console.log(require("node:crypto").randomBytes(32).toString("base64url"))')"
echo "$LIFE_DASHBOARD_SECRET"    # the app needs the same one
node receiver.ts --store store.json
```

Options: `--host` (default `0.0.0.0`), `--port` (default `8765`), `--store` (a JSON file, readable by you only; in memory without it). `--secret` works too, but other users of the machine can read it in the process list. A secret shorter than 16 characters is refused.

Then add `http://<this machine's address>:8765/` as a webhook address in the app, or pair by QR code as in [pairing.md](../../spec/pairing.md).

## Test

```sh
cd receivers/typescript
npm test
```

That runs `node --test receiver.test.ts`: for every case in `vectors/payloads.json` it starts the receiver on a free port, posts the requests with `fetch`, checks each status and compares the store with the case's `state`. It also recomputes every valid signature, posts the requests of the integration's [answer vectors](../../vectors/answers/) to check that the statuses agree, checks the refusals before the body is read, and reads a saved store back.

`npm ci && npm run typecheck` checks the types with `tsc --strict`. TypeScript and the Node.js types are the only packages, and only for that check.

## Left out

The same as the Python receiver: one phone per receiver (`sequence` counts per install), no buckets, no reconciling on `deletions_unavailable` or `window_complete`, no counting. The JSON file is written whole after every payload, which is fine for one phone and a test, not for years of heart rate. It is health data: keep it private.
