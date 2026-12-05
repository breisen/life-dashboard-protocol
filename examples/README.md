# Examples

One request by hand, two forwarders and a receiver, without writing a server first.

| Example | What it is |
|---|---|
| [curl/](curl/) | One signed request with `openssl` and `curl`, as a script: what a sender does, in three lines |
| [node-red/](node-red/) | A forwarder as a Node-RED flow: checks `X-Signature`, answers, and hands the payload to your nodes. It stores nothing |
| [n8n/](n8n/) | A forwarder as an n8n workflow that does the same |
| [docker/](docker/) | A receiver: the [Python reference receiver](../receivers/python/) as a container image, which stores the records |

## Forwarders, not receivers

The Node-RED flow and the n8n workflow verify a request and hand it on. They hold no records, days or buckets, so they are forwarders, not receivers: the rules about the request and the response bind them, and the rules about what is held fall to whatever you put behind them. A forwarder passes [check_receiver.py](../vectors/README.md#check-your-receiver-in-ci) on status only, which shows the first and nothing about the second. Neither example says that it speaks the Life Dashboard Protocol as a receiver, and a workflow built on one does not either until it, with its store, passes the `must` cases on status and storage. The container is a receiver, and passes them that way.

## What the two forwarders do

1. Take the `POST` with the body as raw bytes. This is where a workflow tool goes wrong by default: it parses the JSON for you, and the signature covers the bytes as they arrived, not the parsed object written out again. Each README shows the setting that keeps the bytes.
2. Compute HMAC-SHA256 over those bytes with your secret and compare `sha256=` plus the hex with the whole `X-Signature` header, in constant time.
3. Answer `401` when it does not match, and use nothing from that body.
4. Answer `400` to a body that is not a JSON object as every receiver reads one: invalid UTF-8, half a surrogate pair in a string, a number that fits no double such as `1e400`, arrays and objects nested deeper than 64 levels, the same name twice in one object. And to a body whose `protocol` has another major version than `1`.
5. Answer `200` to everything else. A test ping stops there. Any other payload goes on to your own nodes, as the object the phone sent.

That is the part that checks and answers: R1 to R5, R11 to R13, R16, R29, R30, R39 and R42 of the [Conformance](../spec/README.md#conformance) list, and for a test ping R6. What you build behind it decides the rest. A workflow that stores records keys them on `uuid`, applies `deleted_records`, and orders what arrives late, as [behaviour.md](../spec/behaviour.md) describes. A workflow that only reacts, such as a message when today's steps pass a goal, needs none of that.

## How they are checked

- Both forwarders ran in the real tool against [check_receiver.py](../vectors/README.md#check-your-receiver-in-ci) at `--level may`, on status only, with each of the three secrets, on the 85 cases of version 1.3.0. Node-RED 5.0.10 passed all 85. n8n 2.41.6 passed 83: to the two bodies that are not JSON at all, `body-nan-or-infinity` and `body-cut-off`, n8n itself answers `422` before the workflow runs, which stores nothing either. The check for a name twice in one object was added after that run, and the cases added since are checked by the script below, which runs the same JavaScript.
- A forwarder check in CI: [check_examples.mjs](check_examples.mjs) runs the JavaScript inside both files against every request of [payloads.json](../vectors/payloads.json) and every body of [malformed.json](../vectors/malformed.json), and checks that both still ask their tool for the raw body and that the Node-RED Debug node shows counts only. It checks statuses and what is handed on, nothing about storage. CI runs it on every change to the examples or the vectors:

  ```sh
  node examples/check_examples.mjs
  ```

- CI builds the container image on every pull request that touches it and runs every case of the vectors against the container, on status and on what it stores.
- CI runs the `curl` example against the Python reference receiver, see [curl/](curl/#how-it-is-checked).
