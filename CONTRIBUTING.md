# Contributing

This repository is the source of truth for what a sender sends to a receiver: the Life Dashboard apps today, and any other sender that speaks the protocol. It has one editor, so this page is short. Who decides, and what 1.x promises, is in [GOVERNANCE.md](GOVERNANCE.md).

## Where things go

| You want to | Where |
|---|---|
| Ask a question, or float an idea that is not a proposal yet | [Discussions](https://github.com/owen282000/life-dashboard-protocol/discussions) |
| Fix wording, an example, a wrong unit or a broken link | A pull request here |
| Report that a sender or a receiver does something else than the specification says | The issue form [A sender or receiver disagrees with the specification](https://github.com/owen282000/life-dashboard-protocol/issues/new?template=disagreement.yml), with the version and the body, health values replaced |
| Report that the text, the schema or a vector is wrong or unclear | The issue form [Specification problem](https://github.com/owen282000/life-dashboard-protocol/issues/new?template=specification.yml) |
| Ask for a new field or record type, for the Life Dashboard apps or for a sender of your own | The issue form [Propose a field or record type](https://github.com/owen282000/life-dashboard-protocol/issues/new?template=proposal.yml). [GOVERNANCE.md](GOVERNANCE.md#what-a-proposal-needs) says what it needs. The specification leads: a field is released here before any sender sends it |
| Add a vector for a case receivers get wrong | A pull request here that changes `vectors/generate.py` |
| Add a reference receiver in another language | A pull request here, see [below](#a-receiver-in-another-language) |
| Add an example for another workflow tool | A pull request here, see [below](#an-example-for-another-tool) |
| List a project that uses the protocol | One row in [ADOPTERS.md](ADOPTERS.md#how-to-be-listed) |
| Help to edit the specification | [Becoming a co-editor](GOVERNANCE.md#becoming-a-co-editor) |
| Report a security problem | [SECURITY.md](SECURITY.md), never a public issue |

## How the specification changes

The specification leads the apps: an app sends a new field only after a released version here describes it. Both apps hold this in CI. Their `docs/webhook-schema.json` is the schema of a release here, byte for byte, and their tests fail on any key the app sends that the schema does not declare. Where an app's own `docs/webhook.md` differs from this repository, this repository is right; please open an issue.

The same holds for what an app sends. Where an app at a listed version sends something else than the specification says, that is a bug in the app, and the app is fixed. The exception is a text that is unclear or contradicts itself: that is fixed here, in a patch version ([Problems and changes](spec/README.md#problems-and-changes)).

A sender by someone else follows the same order: the field is released here, then the sender sends it.

Between two releases `main` is the draft of the next version. What is merged there binds nobody until a release carries it, and the released text is the one at the latest tag. [spec/README.md](spec/README.md) says so at its top and lists what the draft adds.

1. **Here first.** A pull request here: the prose in `spec/`, the schema, a vector when a receiver has to do something new, and a line under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md). Then a release, as [RELEASING.md](RELEASING.md) describes. What counts as a patch, a minor or a major version is in [spec/README.md](spec/README.md#versioning).
2. **Then the apps.** The app's pull request copies `schema/payload.schema.json` of that release into its `docs/webhook-schema.json`, unchanged, and sends the new field. Its CI fails until both are there. The table in [spec/README.md](spec/README.md#specification-and-app-versions) gets the first app version that sends it in the next release here.

The answer vectors in [vectors/answers/](vectors/answers/) go the other way: the Home Assistant integration maintains them, and they are copied here unchanged. After a change there, copy both files, update the table in [vectors/answers/README.md](vectors/answers/README.md) and [SHA256SUMS](vectors/answers/SHA256SUMS). CI checks the checksums on every push and compares with the integration once a week.

## Running the checks

With Python 3.11 or newer and Node.js 22.18 or newer, from the root of the repository:

```sh
pip install -r vectors/requirements.txt -r receivers/python/requirements.txt
python3 vectors/generate.py --check
python3 vectors/check_schema.py
python3 .github/scripts/check_docs.py
(cd vectors/answers && sha256sum -c SHA256SUMS)
pytest -q receivers/python
(cd receivers/typescript && npm test)
python3 vectors/check_receiver.py --level may --start "python3 receivers/python/receiver.py --host 127.0.0.1 --port {port} --db {dir}/receiver.db" --state-command "python3 receivers/python/receiver.py --db {dir}/receiver.db --state"
node examples/check_examples.mjs
docker build -f examples/docker/Dockerfile -t life-dashboard-protocol-receiver .
```

`check_docs.py` checks the relative links and headings in every Markdown file, validates the payload examples in `README.md` and `spec/` against the schema, and compares the version in the places [RELEASING.md](RELEASING.md) lists. An example that is not a 1.x payload gets `<!-- schema: skip -->` on the line before its fence. The `check_receiver.py` line checks status and storage: without `--state-command` it checks status only, which does not show that a receiver conforms ([Receivers, forwarders and senders](spec/README.md#receivers-forwarders-and-senders)). CI runs the same, and fails on an em or en dash in any file.

## A receiver in another language

Welcome under `receivers/<language>/`, on these terms: one source file that a reader takes in at once, nothing beyond the language's standard library, a test that posts every case of `vectors/payloads.json` over real HTTP and compares the state, a README like the two that are there, and a job in [ci.yml](.github/workflows/ci.yml). A receiver that needs a framework belongs in your own repository and in [ADOPTERS.md](ADOPTERS.md).

## An example for another tool

Welcome under `examples/<tool>/`, next to the [Node-RED flow and the n8n workflow](examples/), on these terms: it takes the body as raw bytes and checks `X-Signature` over them before it parses anything, it answers `401` on a mismatch and hands only a verified payload on, it holds no secret, its README names the setting that keeps the raw body and the version of the tool it was run with, and it passes `vectors/check_receiver.py` in that tool on status. Such an example stores nothing, so it is a forwarder and not a receiver, and its README says so ([Receivers, forwarders and senders](spec/README.md#receivers-forwarders-and-senders)). Where the logic is code that can run by itself, add it to `examples/check_examples.mjs`, so CI keeps it working.

## Style

Plain sentences, real field names, real JSON. MUST, SHOULD and MAY only where delivery or stored data depends on them. No em or en dashes, no full stop at the end of a heading. Commits and pull request titles are `docs:`, `fix:`, `feat:`, `ci:` or `build:` and a sentence that starts with a capital.

## Licence of contributions

What you contribute is licensed like the file it lands in: the text of the specification under [CC BY 4.0](LICENSE-docs), the schema, the vectors and the code under [MIT](LICENSE).
