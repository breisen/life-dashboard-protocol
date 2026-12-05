# Reference receivers

Two small receivers that pass every case in [vectors/payloads.json](../vectors/payloads.json), on status and on what they store. Each is one file that a reader takes in at once, with nothing beyond the standard library, and a test that posts every case over real HTTP. They show the rules; they are not meant for production as they are.

Both give the same answer to the same bytes, and hold the same afterwards:

- **One way to read a body.** Strict JSON in UTF-8, a byte order mark skipped, `"protocol": null` read as none. A body with half a surrogate pair in a string, with a number that fits no double (`1e400`) or nested deeper than 64 levels gets `400`, and nothing of it is stored. Whatever a body holds, the request gets a status: the tests of both post the few hundred bodies of [vectors/malformed.json](../vectors/malformed.json) and the receiver keeps answering.
- **One way to read a time and a sequence.** A time is read by the one grammar of [payload.md](../spec/payload.md#conventions), with the same pattern and the same arithmetic in both files, and kept as whole nanoseconds, so two times compare to the last digit. Anything else is a missing time. `sequence` is a whole number from 0 to 2^53 - 1, and anything else is a missing one.
- **One order across installs.** Every stored record and day keeps the `sequence` and the `timestamp` of the payload it came from. After a new install, a payload of the earlier install is ordered by its `timestamp`: it does not replace or delete what came from a payload built later.

CI posts the same requests to both and compares what they hold, with [compare_receivers.py](../.github/scripts/compare_receivers.py).

Both bound what they read before the signature check: the size of the body, the time for the request line and headers, for the body and for any one read, and the number of connections at once. Their tests hold 16 stalled connections open next to a request that still gets its answer.

| | Runtime | Store |
|---|---|---|
| [python/](python/) | Python 3.11 or newer | SQLite |
| [typescript/](typescript/) | Node.js 22.18 or newer | Memory, or a JSON file |

To check a receiver of your own over HTTP, also in its CI, see [Check your receiver in CI](../vectors/README.md#check-your-receiver-in-ci). To check a sender, see [Check your sender](../vectors/README.md#check-your-sender).

A receiver in another language is welcome on the same terms, see [CONTRIBUTING.md](../CONTRIBUTING.md#a-receiver-in-another-language).
