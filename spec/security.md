# Security and privacy

What the protocol protects, what it does not, and what that means for a receiver. The requirements are numbered in [Conformance](README.md#conformance); this page explains the ones about security and adds advice. To report a security problem, see [SECURITY.md](../SECURITY.md).

## Contents

- [What on this page is a requirement](#what-on-this-page-is-a-requirement)
- [Health data](#health-data)
- [What each address gets](#what-each-address-gets)
- [What the signature gives](#what-the-signature-gives)
- [TLS and plain HTTP](#tls-and-plain-http)
- [Secrets](#secrets)
- [One secret per person](#one-secret-per-person)
- [Replay](#replay)
- [The pairing link](#the-pairing-link)
- [Stored data and logs](#stored-data-and-logs)
- [Slow and many connections](#slow-and-many-connections)
- [Receive](#receive)
- [Reporting a problem](#reporting-a-problem)

## What on this page is a requirement

This page adds no requirement of its own.

- **Normative:** a sentence with MUST, SHOULD or MAY in capitals and a rule number behind it, such as (R27) or (S13). It repeats that rule of the [Conformance](README.md#conformance) list. Where the wording here and there differ, the list decides, and the difference is an error to report.
- **Informative:** everything else. The reasons, what an attacker gets, what the Life Dashboard apps and receivers do today, and advice such as "do not log bodies". Advice is written without capitals, and a receiver that does not follow it still conforms.

A requirement of an optional part is in the page of that part, [pairing.md](pairing.md) or [answers.md](answers.md), and this page points there.

## Health data

A payload is health data, in the EU a special category of personal data under article 9 of the GDPR. It can hold menstruation, ovulation tests, cervical mucus and sexual activity next to heart rate, weight and sleep. Some fields identify a person without being health data themselves: a record's `source` on iOS often holds the owner's name ("Owen's Apple Watch"), `device` names the phone, and `timezone` says roughly where the phone is. Treat every body, and everything derived from it, as health data of the person whose phone sent it.

## What each address gets

A sender has a list of addresses, and every payload goes to every address in it ([transport.md](transport.md#the-request)). So a user who adds a second address, say a spreadsheet next to a home server, sends that address everything the first one gets, cycle tracking included.

A sender SHOULD let the user choose per address which record types go there, and SHOULD ask before it sends cycle tracking types (`menstruation_period`, `menstruation_flow`, `intermenstrual_bleeding`, `ovulation_test`, `cervical_mucus`, `sexual_activity`, `basal_body_temperature`) to an address that did not get them before (S15). Those are the types whose disclosure can do the most harm, and the ones a user is least likely to expect at a new address.

The Life Dashboard apps do not do this yet: the user chooses the record types once, for all addresses together, and a new address gets them all from its first payload. Until that changes, a user who wants an address to get less has to switch the types off for every address.

A receiver helps from its side by storing only what it uses: a record type it has no use for can be dropped on arrival (the MAY under [Conformance](README.md#conformance)).

## What the signature gives

`X-Signature` ([transport.md](transport.md#signature)) proves that the body was made by someone who holds this address's secret, and that it was not changed on the way.

It does not give:

- **Confidentiality.** The body is readable to anyone who can read the request. That comes from TLS only.
- **Freshness.** There is no timestamp or nonce in the signature, see [Replay](#replay).
- **Binding to the URL.** The signature covers the body, not the address, see [One secret per person](#one-secret-per-person).
- **Which phone sent it.** Every phone with the same secret signs alike.
- **One meaning.** The signature covers bytes, and two parsers can read the same bytes as two payloads: one keeps the first value of a name that stands twice and another the last, one reads `1e400` as infinity and another fails. A forwarder that checks a body and a store that parses it again would then disagree about what was signed. The [parsing contract](transport.md#parsing-the-body) closes that from the receiver's side: every receiver reads a body the same way, or stores nothing from it and refuses it (R29, R39, R42).

## TLS and plain HTTP

Use `https://`. Every hop that terminates TLS reads all of the health data in clear: Home Assistant Cloud webhooks on `hooks.nabu.casa`, a tunnel such as Cloudflare Tunnel, a reverse proxy, a TLS inspection box on a company network. Choose those hops as you would choose who stores the data.

Over plain HTTP anyone on the path reads the body, the custom headers the user added (such as `Authorization`), the `X-Signature` header and the response, including the readings of a [signed answer](answers.md). That gives an attacker on the path four things:

- **The health data** of every payload that passes.
- **Requests to send again.** The signature still detects a changed body, but a captured request verifies again later ([Replay](#replay)).
- **The means to guess the secret.** A body and its `X-Signature` are all it takes to test guesses offline, without touching the receiver ([Secrets](#secrets)). A generated secret of 32 random bytes holds. A typed one that is short or memorable does not, and whoever finds it signs data as that person from then on. So over plain HTTP a typed secret has to be long and random to hold: R15 asks for a generated one, and S14 for a warning below 32 characters.
- **The receiver's place.** Without TLS nothing proves who answers. Whoever is on the path can answer `200` and keep what the phone sends, and the phone counts it as delivered.

**An address does not prove a network.** `http://192.168.1.20:8123` is a [private address](README.md#terms), and the same address exists on every network that uses that range. At home it is the user's server. In a hotel, an office or a train it is someone else's machine, or the machine of whoever takes the address. A phone that keeps sending there hands over the health data, and with it a signature to guess the secret from. Version 1.2 called a private address "the user's own network" and allowed plain HTTP to it without asking. The rules no longer rest on the shape of the address:

- **A sender** never turns `https://` into `http://`, by itself or by following a redirect, and sends plain HTTP only to an address the user entered or confirmed as `http://` (S8).
- **A sender SHOULD send plain HTTP only on a confirmed network** (S13): a network the user confirmed for that address, such as the Wi-Fi network the phone was on when the address was set up, or a VPN the user named. On every other network it holds its deliveries. They stay in [the outbox](behaviour.md#the-outbox) like any payload that could not be delivered, and go out when the phone is back.
- **A sender that sends plain HTTP on any network SHOULD warn** (S13), when the address is added: everyone on a network the phone joins can read what it sends and answer in the receiver's place.
- **A confirmed network narrows the risk and does not end it.** The name of a Wi-Fi network can be imitated, and other people can be on the real one. Only TLS proves the receiver.
- **A receiver** SHOULD be reachable over `https://`, and SHOULD give out a plain `http://` address, in a pairing code or in its instructions, only when it is a private address (R26). A receiver on a home server that is reached as `http://192.168.1.20:8123` is in order; one that hands out `http://health.example.com` is not.

What the apps do:

- On Android plain HTTP is off until the user switches it on. It is one switch for the whole app, described there as meant for a LAN or a VPN, and pairing an `http://` code offers it on the confirmation sheet. From then on every `http://` address is accepted, on any network, to any host.
- On iOS the system decides: plain HTTP goes to IP addresses (public ones too), `.local` names and names without a dot, and iOS refuses it to other names. The pairing sheet warns when the address is a public IP address.

Both meet S8: every `http://` address they send to was entered or confirmed by the user. Neither does what S13 asks. The apps do not bind an address to a network: they send plain HTTP on whatever network the phone is on, and the warnings they give do not say that anyone on another network can read and answer. Until an app release changes that, plain HTTP from the apps fits a phone that stays on the network it was set up on, and `https://` is the answer for every other.

Certificates: Android trusts only the system's certificate authorities, so a receiver with a self-signed certificate or a private certificate authority fails on Android. iOS also trusts a certificate authority profile the user installed and fully trusted. Both apps can present a client certificate (mTLS) when the user installed one.

## Secrets

The secret is the only thing that ties a request to the person who set it up.

- One captured request, body and `X-Signature`, is enough to test guesses for the secret offline, at billions per second, without touching the receiver. A short or memorable secret falls quickly. Over `https://` only a hop that terminates TLS sees a request; over plain HTTP everyone on the path does ([TLS and plain HTTP](#tls-and-plain-http)).
- A receiver SHOULD require a secret (R15) and use a generated one. Whatever generates a secret for the user, a receiver, a pairing flow or a sender, MUST take at least 32 bytes from a cryptographically secure random generator and write them without losing entropy (R27, S9): `secrets.token_hex(32)` in Python and `crypto.randomBytes(32).toString("hex")` in Node.js give 64 hex characters, which is what the integration, the Stack and both apps make. Hashing a password, a timestamp or a device name does not count, whatever its length.
- Both apps have a **Generate** button for a secret that is then typed into a receiver by hand.
- A secret the user typed is not generated, and R27 does not apply to it. A sender SHOULD warn when it is shorter than 32 characters (S14) and still accepts it: receivers that were set up with a short secret exist, and refusing it would cut them off. The apps accept any non-empty secret and do not warn yet.
- An empty secret is a key everyone knows. A receiver that refuses to start without a secret, or with a very short one, prevents that mistake.
- On the phone, Android keeps secrets under a Keystore key and out of backups, and iOS keeps them in the Keychain. A settings export from the apps is encrypted.

## One secret per person

Give every person their own secret. A separate address is not enough: the signature does not cover the URL, so whoever holds a secret can sign a body for every address that accepts that secret. Several phones of one person may share a secret; people who do not trust each other may not.

An address that tells people or phones apart is a routing key, not a credential. A receiver that uses `sequence` gives each install an address of its own for another reason: so that it knows whose counter a number belongs to (R32). Do not make it guessable (`/webhook/u/42` is), and check the signature with that person's own secret. The Life Dashboard Stack's labels (`/webhook/<label>`) share one secret: they separate the phones of one household that trust each other, not people.

## Replay

The signature has no timestamp and no nonce, so the protocol has no replay protection of its own. A request captured on the way, by a hop that terminates TLS or by anyone on the path of a plain `http://` address, can be sent again later, to this receiver or to any other that has the same secret, and it still verifies. What protects a receiver is what it does with a payload it has seen before.

**Why the signature has no timestamp.** The only time in a request is the body's `timestamp`, which says when the payload was built, not when it was sent. Old payloads are legitimate: one waits in the outbox for days while a receiver is down, and a backfill sends years of history. A window on that time, short enough to stop a replay, would refuse those, and the phone drops a refused payload for good after a week. So a receiver does not reject a payload because of its age (R13), nor because its `timestamp` lies in the future (R41), and uses `timestamp`, which the signature covers, to order payloads and not to refuse them. A separate signed sending time would be a change to the signature, so a major version, and it would settle less than it seems: a replay inside the window would still verify, a phone with a wrong clock would be locked out, and the storage rules below would be needed all the same. Those rules are what makes a replay harmless.

What a replay does:

- For a receiver that keys records on `uuid` (R7), a replayed request only delivers the same records again, which are stored once.
- A receiver that also follows the `sequence` rules (R17, R18) does not let an old payload overrule a newer one of the same install: a skipped repeat stays skipped, and a replayed old payload cannot bring back a deleted record or an old day total.
- **Across a new install** `sequence` starts again, and the receiver forgets the old numbers (R19). A replayed payload of the old install often has a higher `sequence` than anything the new install has sent, so by `sequence` it would win. Its `timestamp`, which the signature covers, tells it apart: it was built before the new install began. For such a payload the [effective time](behaviour.md#effective-time) kept with every tombstone, record, day and window of buckets decides (R25, R38, R41). A deleted record does not come back, a record that was edited keeps its newer copy and a day keeps its newer total, because each of those came from a payload that was built later. A receiver keeps its tombstones at least as long as its records for that reason. See [behaviour.md](behaviour.md#a-payload-of-an-earlier-install).
- Versions up to 1.2 left the second half of this open: R25 covered deleted records, and an old copy of an edited record or an old day total could still be put back after a new install. R38 closes it, for a replay and for a payload that simply arrives late.
- **A `timestamp` from the future.** Nobody but the phone can set `timestamp`, but a phone's clock can be wrong. Up to 1.3 a receiver ordered by the `timestamp` as written, and one payload from the year 2099, late or replayed, was read as a new install that began in 2099. From then on the receiver took every payload of the real phone for an old one, and nothing a phone could send repaired it. A receiver now orders by the effective time, which is never later than its own clock (R41), so the next payload the phone builds is the later one again. What is left: a captured payload whose `timestamp` is still in the future counts as built at the moment it is replayed, so until that date has passed a replay can put back what it carried. The phone's next sync brings today's totals back; a record that was edited or deleted since stays as the replay left it until the phone sends it again. Such a payload exists only when the phone's clock was ahead when it was built, and the log line R41 asks for shows every one.
- A receiver that lets the last arrival win, without `sequence`, is affected in full: a replayed old payload puts back the records, deletions and day totals it carried.
- A receiver that stores buckets has to recognise a repeat (R10), or a replay counts samples twice.

**Where a time window does apply.** The [signed answer](answers.md) is the exception, because there the receiver gives something back. A captured heartbeat replayed later would be answered with the readings waiting for the phone. A receiver that hands out readings therefore only does so for a request whose `timestamp` is within 10 minutes of its own clock, the same 10 minutes the phone allows the answer's `issued_at`, see [answers.md](answers.md#the-answer). A heartbeat is never queued, so an old one is always a replay; an old sync payload is still stored, and only gets no readings.

## The pairing link

A [pairing link](pairing.md) carries the address and the secret. Anyone who sees it can sign data as that person.

- **The fragment stays out of servers.** Every value is after the `#`, which a browser never sends, so the secret is not in GitHub Pages' logs, a proxy's or an access log.
- **The browser can keep it.** A link opened in a browser can end up in its history, and in history the browser syncs to an account, before the page's script removes it from the address bar. Scanning inside the app (**Scan a pairing code**) keeps the link out of the browser. Treat a code that was opened in a browser like a password that was typed into one, and rotate it when in doubt.
- **A landing page of another sender** reads the secret in the same way. A receiver that lets the user pick one ([pairing.md](pairing.md#landing-pages)) hands the secret to that page's script: offer only pages whose sender the user chose, and never one a request parameter names.
- **The `lifedashboard://` scheme is not reserved.** On iOS the camera opens the `https` link in Safari, and the landing page hands the code to the app through `lifedashboard://pair`. Another app on the phone that registers the same scheme could receive the code, secret included, and which app iOS picks is not defined. On Android the main button of the landing page is an `intent://` link pinned to the app's package, but the second button, "Open in the app (other browsers)", is a bare `lifedashboard://` link with the same risk. That is why [pairing.md](pairing.md#what-a-receiver-shows) asks a receiver to put the in-app scanner first in its instructions.
- **The landing page reads the secret** to build its buttons. It makes no request, but that is a property of its code, not something the browser enforces: it is as trustworthy as the repository it is served from.
- **A QR code on a screen is a copy of the secret.** A screenshot, a shared screen, a code in a support email or in documentation all hand it out. Show it only to the signed-in user, on request, and offer a new secret in the same place.

## Stored data and logs

- Do not log bodies, and never log the pairing link or the secret. A request line or a webhook id in a log can be a credential: on Home Assistant the webhook id in the URL is one.
- Protect stored bodies and databases like any other health record: file permissions that keep other local users out, encryption at rest where the platform offers it, and access control on whatever shows the data.
- [behaviour.md](behaviour.md#receiver-algorithm) suggests keeping the raw body before responding. Keep it only as long as processing needs it, then delete it.
- Decide how long to keep the data, and delete it when the person asks. Nothing in the protocol does that for the receiver.

## Slow and many connections

Everything before the signature check is open to anyone who can reach the address. R23 asks a receiver to bound and time the read of the body; in practice that means three limits, and a receiver without them can be stopped by a handful of connections that send one byte a minute:

- a limit on the bytes read, counted as they arrive and not taken from `Content-Length`
- a timeout on every read from the socket, the headers included, so that a connection that stalls is dropped
- a limit on the connections handled at once, with the rest waiting or refused, so that slow ones cannot use up every worker

The [reference receivers](../receivers/) set all three. A receiver behind a reverse proxy can leave them to the proxy, when the proxy buffers the whole request before it passes it on.

## Receive

With Receive switched on, a receiver can write measurements into the user's Health Connect through the [signed answer](answers.md), within the types the user switched on and holds the write permission for. The user trusts the receiver with that. Android asks for readings only when the address has a secret, and checks the answer's signature, the request it answers and its age before it writes anything.

## Reporting a problem

A security problem in the protocol, the vectors or the reference receivers goes through [SECURITY.md](../SECURITY.md), not a public issue. The apps, the Home Assistant integration and the Stack each have their own security policy in their repository.
