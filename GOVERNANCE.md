# Governance

Who decides what goes into the Life Dashboard Protocol, how, and what stays stable. It is short because the project is small.

## The editor

The editor is [Owen Vogelaar](https://github.com/owen282000), who also maintains the Life Dashboard apps and receivers. The editor merges changes and tags releases.

Decisions are made in public, in this repository:

- A question or an idea starts in [Discussions](https://github.com/owen282000/life-dashboard-protocol/discussions).
- A proposal or a problem is an [issue](https://github.com/owen282000/life-dashboard-protocol/issues/new/choose), and a change is a pull request.
- The reason for a decision is written in that issue or pull request, also when the answer is no.
- Security reports are the one exception, see [SECURITY.md](SECURITY.md). Their outcome is published afterwards.

The Life Dashboard apps have no shortcut. A field they want goes through the same issue and the same release as anyone else's, and they send it only after a release here describes it. Both apps check that in CI. The specification leads them: where an app sends something else than the text says, the app has a bug, unless the text is unclear or contradicts itself ([Problems and changes](spec/README.md#problems-and-changes)).

## Who can propose

Anyone: someone who writes a receiver, someone who builds another sender, a user who misses a type. A sender that is not a Life Dashboard app is welcome to propose the fields and record types it needs. The specification is not limited to what the Life Dashboard apps read.

## What a proposal needs

Open an issue with the form [Propose a field or record type](https://github.com/owen282000/life-dashboard-protocol/issues/new?template=proposal.yml). It asks for:

1. **The use case.** What a receiver can do with it that it cannot do now.
2. **The source on each platform.** The Health Connect record type and the HealthKit type it comes from, with their units and enums, where the platform has it. A type that exists on one platform, or on neither because it comes from another device, is fine: say so.
3. **The schema.** The key, the fields with their types and units, which are optional, and an example as JSON.
4. **A vector.** At least one payload that carries it, for `vectors/generate.py`, when a receiver has to do something new with it.
5. **Compatibility within 1.x.** A receiver written for any earlier 1.x keeps working: the field is optional, or the record type is a new top-level key, and nothing that exists changes its meaning or unit. [Versioning](spec/README.md#versioning) says what counts.

The editor answers in the issue. A proposal that meets this list is normally accepted. When it is declined, or when people disagree, the editors decide and write down why. An accepted proposal becomes a pull request with the prose, the schema, the vector and a changelog line, and is released in a minor version, as [CONTRIBUTING.md](CONTRIBUTING.md#how-the-specification-changes) describes. Whoever proposed it may write that pull request, and does not have to.

## Becoming a co-editor

The protocol should not depend on one person or one product. The maintainer of an implementation by someone else can become a co-editor when:

- the implementation, a sender or a receiver, is listed in [ADOPTERS.md](ADOPTERS.md) and runs the checks of this repository in its CI, and
- that maintainer has had at least one change to `spec/`, `schema/` or `vectors/` merged here.

Ask in an issue, or the editor asks you. The editors decide in that issue. A co-editor reviews and merges changes like the editor does. From the moment there are two editors, a change to `spec/` or `schema/` needs the approval of an editor who did not write it. A co-editor who has not taken part for a year can be asked to step back, in an issue as well.

Changes to this page are made the same way as changes to the specification: a pull request, in public.

## What 1.x promises

- **No breaking change within 1.x.** A receiver written for any 1.x version keeps working with every later 1.x version: it reads every later 1.x payload as before. A minor version adds optional fields, record types and values, see [Versioning](spec/README.md#versioning).
- **No requirement tightened without a reason that is written down.** A minor version adds or sharpens a requirement only where the known implementations already meet it, where it is about something that same version adds, or to fix a security problem, and then the changelog says so. Anything else that makes a conforming implementation stop conforming waits for 2.0. The exact rule is under [Requirements in a minor version](spec/README.md#requirements-in-a-minor-version).
- **A 2.0 is announced at least 6 months before it is released**, in the [changelog](CHANGELOG.md), in an issue and in Discussions. No sender sends a 2.0 body before that release.
- **A 1.x receiver stays correct when 2.0 exists.** A body without `protocol`, or with a `protocol` whose major version is `1`, stays a 1.x body for good. A 2.0 body says so in its `protocol` field, so a 1.x receiver recognises it and refuses it, and never reads it as something it is not (R11 and R16 in [Conformance](spec/README.md#conformance)).
- **Security fixes for the latest 1.x.** A flaw in the design is fixed in the latest 1.x version, in a way that keeps existing receivers working wherever that is possible. [SECURITY.md](SECURITY.md) says how to report one.

## The name

The name is Life Dashboard Protocol, and it stays, also when other senders speak it and other people help to edit it.

An implementation may say that it **speaks the Life Dashboard Protocol 1.x** when it conforms. What conforming is, and how it is shown, is defined in one place: [Receivers, forwarders and senders](spec/README.md#receivers-forwarders-and-senders) in the specification. This page does not define it again. What follows from that definition for the name:

- **A receiver** may say it when every `must` case of the [vectors](vectors/README.md) passes on status and on what it stores: `vectors/check_receiver.py` with a `--state-command`. A run on status only does not give the right to say it.
- **A sender** may say it when it meets the sender MUSTs, with `vectors/check_sender.py` and the [schema](schema/payload.schema.json) as the check.
- **A forwarder**, which checks the signature and hands the payload on without storing it, is not a receiver. It says that it is a forwarder for the Life Dashboard Protocol, and the badge below is not for a forwarder by itself.

Nobody has to ask first. The statement is the implementer's own: this project does not certify implementations. Take it down when the implementation stops passing.

A badge for a README:

```markdown
[![Speaks the Life Dashboard Protocol 1.x](https://img.shields.io/badge/Life%20Dashboard%20Protocol-1.x%20compatible-30b77e)](https://github.com/owen282000/life-dashboard-protocol)
```

It shows as "Life Dashboard Protocol | 1.x compatible" and links here.
