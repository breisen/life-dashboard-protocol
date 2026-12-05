# Examples

Three ways to receive the Life Dashboard Protocol without writing a server first.

| Example | What it is |
|---|---|
| [node-red/](node-red/) | A Node-RED flow: checks `X-Signature`, answers, and hands the payload to your nodes |
| [n8n/](n8n/) | An n8n workflow that does the same |
| [docker/](docker/) | The [Python reference receiver](../receivers/python/) as a container image, which also stores the records |

## What the two workflow examples do

1. Take the `POST` with the body as raw bytes. This is where a workflow tool goes wrong by default: it parses the JSON for you, and the signature covers the bytes as they arrived, not the parsed object written out again. Each README shows the setting that keeps the bytes.
2. Compute HMAC-SHA256 over those bytes with your secret and compare `sha256=` plus the hex with the whole `X-Signature` header, in constant time.
3. Answer `401` when it does not match, and use nothing from that body.
4. Answer `400` to a body that is not a JSON object, or whose `protocol` has another major version than `1`.
5. Answer `200` to everything else. A test ping stops there. Any other payload goes on to your own nodes, as the object the phone sent.

That is the part of a receiver that checks and answers: R1 to R3, R11 to R13 and R16 of the [Conformance](../spec/README.md#conformance) list, and R6 for a test ping. What you build behind it decides the rest. A workflow that stores records keys them on `uuid` and applies `deleted_records`, as [behaviour.md](../spec/behaviour.md) describes. A workflow that only reacts, such as a message when today's steps pass a goal, needs none of that.

## How they are checked

- Both ran in the real tool against [check_receiver.py](../vectors/README.md#check-your-receiver-in-ci) at `--level may`: every case of the vectors, with each of the three secrets. Node-RED 5.0.10 and n8n 2.41.6.
- [check_examples.mjs](check_examples.mjs) runs the JavaScript inside both files against every request of [payloads.json](../vectors/payloads.json) and checks that both still ask their tool for the raw body. CI runs it on every change to the examples or the vectors:

  ```sh
  node examples/check_examples.mjs
  ```

- CI builds the container image on every pull request that touches it and runs every case of the vectors against the container.
