# Releasing

For the maintainer: how a version of the specification is tagged and published. The specification itself is not built. A tag does publish one artifact: the container image of the Python reference receiver, `ghcr.io/owen282000/life-dashboard-protocol-receiver`, for amd64 and arm64 with a provenance attestation, by [docker.yml](.github/workflows/docker.yml).

## Version tags

The git tag is the version: strict semver without a prefix (`1.0.1`, not `v1.0.1`), as in the other Life Dashboard repositories. A tag never moves; a mistake is a new patch version. What counts as a patch, a minor or a major version is in [spec/README.md](spec/README.md#versioning).

The version is written in these places, and CI (`.github/scripts/check_docs.py`) fails when they differ, and on a tag push when the tag differs from them:

- the `Spec-X.Y.Z` badge in [README.md](README.md)
- the title of [spec/README.md](spec/README.md)
- `title` and `$id` in [schema/payload.schema.json](schema/payload.schema.json)
- `SPEC_VERSION` in [vectors/generate.py](vectors/generate.py), written to `payloads.json`
- the newest version section in [CHANGELOG.md](CHANGELOG.md)

## Cutting a release

1. Make sure `## [Unreleased]` in [CHANGELOG.md](CHANGELOG.md) says everything that changed, then move it under `## [X.Y.Z] - <date>` and update the links at the bottom.
2. Set the version in the places above and run `python3 vectors/generate.py`.
3. For a minor version: add the app versions that send the change to the table in [spec/README.md](spec/README.md#specification-and-app-versions).
4. Merge, then tag and push:

   ```sh
   git tag X.Y.Z
   git push origin X.Y.Z
   ```

5. Create the GitHub release on the tag, with the changelog section as its notes.
6. Check that the image workflow published the tag. The first time only: make the package public in its settings on GitHub (Packages, Package settings, Change visibility).

Once, in the repository settings: switch on immutable releases, so a published version cannot be changed afterwards, and private vulnerability reporting for [SECURITY.md](SECURITY.md).

## Versions pinned by hand

Dependabot updates the workflow actions, the Python packages in `vectors/requirements.txt` and `receivers/python/requirements.txt`, and TypeScript and the Node.js types in `receivers/typescript`. It does not see the actionlint image in [ci.yml](.github/workflows/ci.yml) or the Python and Node.js versions of the CI matrix; check those before a release.
