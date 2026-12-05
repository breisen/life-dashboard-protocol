# Reference receivers

Two small receivers that pass every case in [vectors/payloads.json](../vectors/payloads.json). Each is one file that a reader takes in at once, with nothing beyond the standard library, and a test that posts every case over real HTTP. They show the rules; they are not meant for production as they are.

Both give the same answer to the same bytes: strict JSON in UTF-8, a byte order mark skipped, `"protocol": null` read as none. Both bound what they read before the signature check: the size of the body, the time for the request line and headers, for the body and for any one read, and the number of connections at once. Their tests hold 16 stalled connections open next to a request that still gets its answer.

| | Runtime | Store |
|---|---|---|
| [python/](python/) | Python 3.11 or newer | SQLite |
| [typescript/](typescript/) | Node.js 22.18 or newer | Memory, or a JSON file |

To check a receiver of your own over HTTP, also in its CI, see [Check your receiver in CI](../vectors/README.md#check-your-receiver-in-ci). To check a sender, see [Check your sender](../vectors/README.md#check-your-sender).

A receiver in another language is welcome on the same terms, see [CONTRIBUTING.md](../CONTRIBUTING.md#a-receiver-in-another-language).
