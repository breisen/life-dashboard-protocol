# Contributing

This repository is the source of truth for what the Life Dashboard apps send to a receiver. It is a one-person project, so this page is short.

## Where things go

| You want to | Where |
|---|---|
| Fix wording, an example, a wrong unit or a broken link | A pull request here |
| Report that an app sends something the specification does not describe, or the other way round | An issue here, with the app version and the body, health values replaced |
| Ask for a new field or record type | An issue for the app that would send it: [Android](https://github.com/owen282000/life-dashboard-companion-app/issues) or [iOS](https://github.com/owen282000/life-dashboard-companion-app-ios/issues). The specification follows the apps |
| Add a vector for a case receivers get wrong | A pull request here that changes `vectors/generate.py` |
| Add a reference receiver in another language | A pull request here, see [below](#a-receiver-in-another-language) |
| List a project that uses the protocol | One row in [ADOPTERS.md](ADOPTERS.md) |
| Report a security problem | [SECURITY.md](SECURITY.md), never a public issue |

## How the specification changes

The specification describes what the apps send. It does not lead them: a field is here because an app sends it. Where an app's own `docs/webhook.md` or schema differs from this repository, this repository is meant to be right; please open an issue.

1. **Here first.** An app change that adds to the wire comes with a pull request here: the prose in `spec/`, the schema, a vector when a receiver has to do something new, and a line under `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md). What counts as a patch, a minor or a major version is in [spec/README.md](spec/README.md#versioning).
2. **Then the apps.** The app's pull request links to the one here. The version is released when the first app release that sends the change is out, and the table in [spec/README.md](spec/README.md#specification-and-app-versions) gets that app version.
3. **Then the copies.** `docs/webhook-schema.json` in the Android repository follows `schema/payload.schema.json`.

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
python3 vectors/check_receiver.py --level may --start "python3 receivers/python/receiver.py --host 127.0.0.1 --port {port} --db :memory:"
```

`check_docs.py` checks the relative links and headings in every Markdown file, validates the payload examples in `README.md` and `spec/` against the schema, and compares the version in the places [RELEASING.md](RELEASING.md) lists. An example that is not a 1.x payload gets `<!-- schema: skip -->` on the line before its fence. CI runs the same, and fails on an em or en dash in any file.

## A receiver in another language

Welcome under `receivers/<language>/`, on these terms: one source file that a reader takes in at once, nothing beyond the language's standard library, a test that posts every case of `vectors/payloads.json` over real HTTP and compares the state, a README like the two that are there, and a job in [ci.yml](.github/workflows/ci.yml). A receiver that needs a framework belongs in your own repository and in [ADOPTERS.md](ADOPTERS.md).

## Style

Plain sentences, real field names, real JSON. MUST, SHOULD and MAY only where delivery or stored data depends on them. No em or en dashes, no full stop at the end of a heading. Commits and pull request titles are `docs:`, `fix:`, `feat:`, `ci:` or `build:` and a sentence that starts with a capital.

## Licence of contributions

What you contribute is licensed like the file it lands in: the text of the specification under [CC BY 4.0](LICENSE-docs), the schema, the vectors and the code under [MIT](LICENSE).
