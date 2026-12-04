# Security and privacy

What the protocol protects, what it does not, and what that means for a receiver. The requirements are numbered in [Conformance](README.md#conformance); this page explains the ones about security and adds advice. To report a security problem, see [SECURITY.md](../SECURITY.md).

## Contents

- [Health data](#health-data)
- [What the signature gives](#what-the-signature-gives)
- [TLS and plain HTTP](#tls-and-plain-http)
- [Secrets](#secrets)
- [One secret per person](#one-secret-per-person)
- [Replay](#replay)
- [The pairing link](#the-pairing-link)
- [Stored data and logs](#stored-data-and-logs)
- [Receive](#receive)
- [Reporting a problem](#reporting-a-problem)

## Health data

A payload is health data, in the EU a special category of personal data under article 9 of the GDPR. It can hold menstruation, ovulation tests, cervical mucus and sexual activity next to heart rate, weight and sleep. Some fields identify a person without being health data themselves: a record's `source` on iOS often holds the owner's name ("Owen's Apple Watch"), `device` names the phone, and `timezone` says roughly where the phone is. Treat every body, and everything derived from it, as health data of the person whose phone sent it.

## What the signature gives

`X-Signature` ([transport.md](transport.md#signature)) proves that the body was made by someone who holds this address's secret, and that it was not changed on the way.

It does not give:

- **Confidentiality.** The body is readable to anyone who can read the request. That comes from TLS only.
- **Freshness.** There is no timestamp or nonce in the signature, see [Replay](#replay).
- **Binding to the URL.** The signature covers the body, not the address, see [One secret per person](#one-secret-per-person).
- **Which phone sent it.** Every phone with the same secret signs alike.

## TLS and plain HTTP

Use `https://`. Every hop that terminates TLS reads all of the health data in clear: Home Assistant Cloud webhooks on `hooks.nabu.casa`, a tunnel such as Cloudflare Tunnel, a reverse proxy, a TLS inspection box on a company network. Choose those hops as you would choose who stores the data.

The apps send plain `http://` only after an explicit choice:

- On Android the user switches on plain HTTP. It is one switch for the whole app, and pairing an `http://` code switches it on as well. From then on every `http://` address is accepted, on any network, to any host.
- On iOS the app allows plain HTTP to IP addresses (public ones too), `.local` names and names without a dot; iOS refuses it to other names. The pairing sheet warns when the address is a public IP address.

Over plain HTTP anyone on the path reads the body, the custom headers the user added (such as `Authorization`) and the response, including the readings of a [signed answer](answers.md). The signature still detects a changed body, but a captured request can be replayed. Plain HTTP is for a home network the user controls.

Certificates: Android trusts only the system's certificate authorities, so a receiver with a self-signed certificate or a private certificate authority fails on Android. iOS also trusts a certificate authority profile the user installed and fully trusted. Both apps can present a client certificate (mTLS) when the user installed one.

## Secrets

The secret is the only thing that ties a request to the person who set it up.

- One captured request, body and `X-Signature`, is enough to test guesses for the secret offline, at billions per second, without touching the receiver. A short or memorable secret falls quickly.
- A receiver SHOULD require a secret (R15) and use a generated one: at least 128 bits from a cryptographically secure random generator; 32 bytes, such as `secrets.token_hex(32)`, is what the integration and the Stack use. A receiver that generates secrets for [pairing](pairing.md#the-secret) has this as a requirement there.
- Both apps have a **Generate** button for a secret typed into a receiver by hand. The apps accept any non-empty secret, so the strength is the receiver's and the user's choice.
- An empty secret is a key everyone knows. A receiver that refuses to start without a secret, or with a very short one, prevents that mistake.
- On the phone, Android keeps secrets under a Keystore key and out of backups, and iOS keeps them in the Keychain. A settings export from the apps is encrypted.

## One secret per person

Give every person their own secret. A separate address is not enough: the signature does not cover the URL, so whoever holds a secret can sign a body for every address that accepts that secret. Several phones of one person may share a secret; people who do not trust each other may not.

An address that tells people apart is a routing key, not a credential. Do not make it guessable (`/webhook/u/42` is), and check the signature with that person's own secret. The Life Dashboard Stack's labels (`/webhook/<label>`) share one secret: they separate the phones of one household that trust each other, not people.

## Replay

Version 1.0 has no replay protection beyond idempotency on `uuid`. A request captured on the way, by a hop that terminates TLS or by anyone on the path of a plain `http://` address, can be sent again later, to this receiver or to any other that has the same secret, and it still verifies.

What a replay does:

- For a receiver that keys records on `uuid` (R7), a replayed request only delivers the same records again, which are stored once. A receiver that also follows the `sequence` rules (R17, R18) does not let an old payload overrule a newer one either: a skipped repeat stays skipped, and a replayed old payload cannot bring back a deleted record or an old day total.
- A receiver that lets the last arrival win, without `sequence`, is affected: a replayed old payload puts back the records, deletions and day totals it carried.
- A receiver that stores buckets has to recognise a repeat (R10), or a replay counts samples twice.

Old timestamps are legitimate: a payload can wait in the outbox for days, and a backfill sends history. So a receiver does not reject a payload because of its age (R13), and the payload itself cannot be protected by a time window.

The [signed answer](answers.md) is the exception, because there the receiver gives something back. A captured heartbeat replayed later would be answered with the readings waiting for the phone. A receiver that hands out readings therefore only does so for a request whose `timestamp` is within 10 minutes of its own clock, see [answers.md](answers.md#the-answer).

## The pairing link

A [pairing link](pairing.md) carries the address and the secret. Anyone who sees it can sign data as that person.

- **The fragment stays out of servers.** Every value is after the `#`, which a browser never sends, so the secret is not in GitHub Pages' logs, a proxy's or an access log.
- **The browser can keep it.** A link opened in a browser can end up in its history, and in history the browser syncs to an account, before the page's script removes it from the address bar. Scanning inside the app (**Scan a pairing code**) keeps the link out of the browser. Treat a code that was opened in a browser like a password that was typed into one, and rotate it when in doubt.
- **The `lifedashboard://` scheme is not reserved.** On iOS the camera opens the `https` link in Safari, and the landing page hands the code to the app through `lifedashboard://pair`. Another app on the phone that registers the same scheme could receive the code, secret included, and which app iOS picks is not defined. On Android the main button of the landing page is an `intent://` link pinned to the app's package, but the second button, "Open in the app (other browsers)", is a bare `lifedashboard://` link with the same risk. Receivers SHOULD put the in-app scanner first in their instructions (see [pairing.md](pairing.md#what-a-receiver-shows)).
- **The landing page reads the secret** to build its buttons. It makes no request, but that is a property of its code, not something the browser enforces: it is as trustworthy as the repository it is served from.
- **A QR code on a screen is a copy of the secret.** A screenshot, a shared screen, a code in a support email or in documentation all hand it out. Show it only to the signed-in user, on request, and offer a new secret in the same place.

## Stored data and logs

- Do not log bodies, and never log the pairing link or the secret. A request line or a webhook id in a log can be a credential: on Home Assistant the webhook id in the URL is one.
- Protect stored bodies and databases like any other health record: file permissions that keep other local users out, encryption at rest where the platform offers it, and access control on whatever shows the data.
- [behaviour.md](behaviour.md#receiver-algorithm) suggests keeping the raw body before responding. Keep it only as long as processing needs it, then delete it.
- Decide how long to keep the data, and delete it when the person asks. Nothing in the protocol does that for the receiver.

## Receive

With Receive switched on, a receiver can write measurements into the user's Health Connect through the [signed answer](answers.md), within the types the user switched on and holds the write permission for. The user trusts the receiver with that. Android asks for readings only when the address has a secret, and checks the answer's signature, the request it answers and its age before it writes anything.

## Reporting a problem

A security problem in the protocol, the vectors or the reference receivers goes through [SECURITY.md](../SECURITY.md), not a public issue. The apps, the Home Assistant integration and the Stack each have their own security policy in their repository.
