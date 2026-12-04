# TypeScript reference receiver

A minimal receiver for the Life Dashboard Protocol in one file, [receiver.ts](receiver.ts), for Node.js with no dependencies (`node:http`, `node:crypto`). It keeps what it receives in memory, or in a JSON file with `--store`. It handles every case in [vectors/payloads.json](../../vectors/payloads.json) and does the same as the [Python receiver](../python/): it checks `X-Signature` over the raw body in constant time and answers `401` when it does not match, `400` for a body that is not a JSON object, `200` without storing anything for a test ping, and otherwise stores deletions, records by payload key and `uuid`, and days by key and `date`, with `sequence` deciding what a late payload may still change.

The answer is `{"ok": true}` without an `X-Signature` header: it does not implement the optional [signed answer](../../spec/answers.md).

## Run

Node.js 22.6 or newer runs the TypeScript file directly, with type stripping (Node 23.6 and newer do it without the flag):

```sh
cd receivers/typescript
node --experimental-strip-types receiver.ts --secret YOUR_SECRET --store store.json
```

Options: `--host` (default `0.0.0.0`), `--port` (default `8765`), `--store` (a JSON file; in memory without it). On Node.js 20, run it with [tsx](https://www.npmjs.com/package/tsx) instead: `npx tsx receiver.ts --secret YOUR_SECRET`. The code uses no API newer than Node.js 20.

Make a secret with `node -e 'console.log(require("node:crypto").randomBytes(32).toString("hex"))'`, give the app the same one, and add `http://<this machine's address>:8765/` as a webhook address, or pair by QR code as in [pairing.md](../../spec/pairing.md).

## Test

```sh
cd receivers/typescript
npm test
```

That runs `node --experimental-strip-types --test receiver.test.ts`: for every case in `vectors/payloads.json` it starts the receiver on a free port, posts the requests with `fetch`, checks each status and compares the store with the case's `state`. It also recomputes every valid signature, and posts the requests of the integration's [answer vectors](../../vectors/answers/) to check that the statuses agree.

## Left out

The same as the Python receiver: one phone per receiver (`sequence` counts per install), no buckets, no reconciling on `deletions_unavailable` or `window_complete`, bodies up to 32 MB. The JSON file is written whole after every payload, which is fine for one phone and a test, not for years of heart rate.
