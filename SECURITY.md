# Security policy

This repository holds a specification, a schema, test vectors, two small reference receivers and a few examples. A security problem here is a flaw in the design, or in code that people copy or run. What the protocol protects and what it does not is in [spec/security.md](spec/security.md).

## Supported versions

The latest 1.x version of the specification, and the reference receivers and the examples on `main`, with the container image of the latest release. A flaw in the design is fixed in the latest 1.x, as [GOVERNANCE.md](GOVERNANCE.md#what-1x-promises) promises.

## Reporting a vulnerability

Please do not open a public issue for a security vulnerability.

Report it through [GitHub's private vulnerability reporting](https://github.com/owen282000/life-dashboard-protocol/security/advisories/new) for this repository. If you do not have a GitHub account, email owen282000@hotmail.com instead, with "Security" in the subject.

Useful in a report: the document and section, or the file, what an attacker needs (a position on the network, a captured request, the pairing link, an app on the same phone), and the steps or the request that show it.

### What happens next

- You get a reply within 7 days, confirming the report and saying whether it is in scope.
- A flaw in the design is fixed in the specification, the apps and the receivers together, and published as a [GitHub security advisory](https://github.com/owen282000/life-dashboard-protocol/security/advisories) once the releases that fix it are out. If that takes longer than 30 days, you hear why and when to expect it.
- You are credited in the advisory and the changelog by the name you choose, unless you prefer not to be named.

The project has one maintainer and no bug bounty.

## Scope

- **The signature.** A way to get a payload accepted by a receiver that follows [transport.md](spec/transport.md#signature) without knowing the secret, or a rule in the specification that leads a receiver to compare it unsafely.
- **Pairing.** The secret leaving the part of the pairing link after the `#`, or a link that makes an app send to an address or with a secret the user did not see. See [pairing.md](spec/pairing.md).
- **The signed answer.** An answer that can be forged, or replayed for another request, under the rules of [answers.md](spec/answers.md).
- **Reading a body.** A signed body that two receivers which follow the [parsing contract](spec/transport.md#parsing-the-body) read as two different payloads, or one that makes a receiver which follows it stop or drop the connection.
- **Ordering.** A request, late or sent again, that makes a receiver which follows [behaviour.md](spec/behaviour.md) put older data back over newer data, or refuse newer data from then on.
- **The reference receivers.** Anything parsed or stored before the signature check, a comparison that leaks how much of a signature was right, a way to make them hold memory or threads without sending a body, or health data or the secret in their output.
- **The examples.** A way to get the Node-RED flow or the n8n workflow in [examples/](examples/) to hand on a payload whose signature does not match, or anything in the [container image](examples/docker/) that exposes the database or the secret.
- **A vector that teaches the wrong thing.** A case in `vectors/` whose expected status or state makes a receiver accept what it should refuse.

Known and by design in 1.x, see [spec/security.md](spec/security.md#replay): the signature covers the body only, without a timestamp or nonce, so a captured request verifies again later. A receiver that deduplicates on `uuid` stores the records it re-delivers once. Old timestamps are legitimate (the outbox, a backfill), so a receiver cannot refuse a payload for its age. One replay still changes something, and [spec/security.md](spec/security.md#replay) describes it: a captured payload whose `timestamp` is still in the future.

Out of scope here, each with its own policy: the [Android app](https://github.com/owen282000/life-dashboard-companion-app/security/policy), the [iOS app](https://github.com/owen282000/life-dashboard-companion-app-ios/security/policy), the [Home Assistant integration](https://github.com/owen282000/life-dashboard-ha/security/policy) and the [Stack](https://github.com/owen282000/life-dashboard-stack/security/policy). A sender or a receiver by someone else is reported to its own maintainer; a flaw it shares with the design is in scope here.
