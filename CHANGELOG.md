# Changelog

The version of the specification, not of the apps. [spec/README.md](spec/README.md#versioning) says how it is numbered.

Each version lists the app versions it describes, then what was **Added** (minor), what was **Corrected** or **Clarified** (patch), and what changed in the schema and the vectors. Work that is merged and not released is under **Unreleased**.

## [Unreleased]

### Clarified

- The iPhone app rounds `body_mass_index.kilograms_per_square_meter` to 1 decimal ([platforms.md](spec/platforms.md)).

## [1.1.0] - 2026-12-05

Describes the iPhone app from 1.16.0; Android 1.36.0 and the receivers are unchanged.

### Added

- **Record types** `body_mass_index` (`kilograms_per_square_meter`) and `waist_circumference` (`meters`), iOS only, instant, from Apple Health's body mass index and waist circumference ([payload.md](spec/payload.md#body), [platforms.md](spec/platforms.md)). A 1.0 receiver ignores them (R4).
- **Schema**: both types.
- **Vectors**: `ios-body-measurements` (SHOULD), an iOS sync with both next to a steps record.

### Clarified

- The specification leads the apps: a field is released here before an app sends it, and both apps check that in CI against the schema of a release ([spec/README.md](spec/README.md#versioning), [CONTRIBUTING.md](CONTRIBUTING.md#how-the-specification-changes)). Until now the text said the specification followed the apps.

## [1.0.1] - 2026-12-04

Tooling only. The specification, the schema and the vectors are unchanged apart from the version they name; a receiver or app that follows 1.0.0 follows 1.0.1.

- **Vectors**: [check_receiver.py](vectors/check_receiver.py) posts the payload vectors to a running receiver and checks the status of every request and that no response looks like a signed answer (R12). It cannot see what a receiver stores. [Check your receiver in CI](vectors/README.md#check-your-receiver-in-ci) has an example workflow for GitHub Actions and the schema check for your own sample payloads. CI runs it against both reference receivers.

## [1.0.0] - 2026-12-04

The first written version. It describes what Life Dashboard for Android 1.36.0 and Life Dashboard for iPhone 1.15.0 send, and what the Home Assistant integration 1.8.1 and the Life Dashboard Stack 1.3.0 do as receivers.

- **Specification**: the signed request and its response statuses ([transport.md](spec/transport.md)), every key, type and unit of the body ([payload.md](spec/payload.md)), repeats, ordering on `sequence`, tombstones, new installs, deletions, sleep sessions, daily totals, buckets and backfill ([behaviour.md](spec/behaviour.md)), the differences between Android and iOS ([platforms.md](spec/platforms.md)), every exercise type ([exercise-types.md](spec/exercise-types.md)), security and privacy ([security.md](spec/security.md)), and the optional pairing link ([pairing.md](spec/pairing.md)) and signed answer ([answers.md](spec/answers.md)).
- **Conformance**: one numbered list of receiver and sender requirements, and a versioning policy, in [spec/README.md](spec/README.md#conformance). A body without a `protocol` field is 1.x; a later major version carries `protocol`.
- **Schema**: JSON Schema draft-07 for every request body of both apps, with open objects.
- **Vectors**: payload vectors built from the apps' documentation and code and checked against the schema, and the answer vectors copied from the Home Assistant integration.
- **Reference receivers** in Python and TypeScript, tested against the vectors.

[Unreleased]: https://github.com/owen282000/life-dashboard-protocol/compare/1.1.0...HEAD
[1.1.0]: https://github.com/owen282000/life-dashboard-protocol/releases/tag/1.1.0
[1.0.1]: https://github.com/owen282000/life-dashboard-protocol/releases/tag/1.0.1
[1.0.0]: https://github.com/owen282000/life-dashboard-protocol/releases/tag/1.0.0
