<p align="center">
  <img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/readme-icon-256.png" alt="Life Dashboard icon" width="128" height="128">
</p>

<h1 align="center">Life Dashboard Protocol</h1>

<p align="center">
  <b>How a phone sends its health data and screen time to your own server: one signed JSON POST, written down so you can build on it.</b><br>
  From Health Connect on Android and Apple Health on iPhone, to any HTTPS endpoint.
</p>

<p align="center">
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/Spec-1.0.1-30b77e" alt="Specification version 1.0.1"></a>
  <a href="https://github.com/owen282000/life-dashboard-protocol/actions/workflows/ci.yml"><img src="https://img.shields.io/github/actions/workflow/status/owen282000/life-dashboard-protocol/ci.yml?branch=main&label=CI" alt="CI status"></a>
  <a href="LICENSE-docs"><img src="https://img.shields.io/badge/Spec%20licence-CC%20BY%204.0-blue" alt="Specification licensed under CC BY 4.0"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/Code%20licence-MIT-blue" alt="Schema, vectors and code licensed under MIT"></a>
</p>

<p align="center">
  <a href="#in-30-seconds"><b>In&nbsp;30&nbsp;seconds</b></a>
  &nbsp;·&nbsp;
  <a href="spec/README.md">Specification</a>
  &nbsp;·&nbsp;
  <a href="schema/payload.schema.json">Schema</a>
  &nbsp;·&nbsp;
  <a href="vectors/">Test&nbsp;vectors</a>
  &nbsp;·&nbsp;
  <a href="receivers/">Reference&nbsp;receivers</a>
</p>

<!-- life-dashboard:nav -->
<p align="center">
  <sub>Life Dashboard: <a href="https://github.com/owen282000/life-dashboard-companion-app">Android app</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-companion-app-ios">iPhone app</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-ha">Home Assistant integration</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-stack">Grafana stack</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-sleep-card">Sleep card</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-screen-time-card">Screen time cards</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-year-card">Year card</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-activity-card">Activity card</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-before-bed-card">Before bed card</a> &nbsp;·&nbsp; <b>Protocol</b></sub>
</p>
<!-- /life-dashboard:nav -->

Your health data is on your phone. This protocol takes it from there straight to a server you run, with no service in between. The phone signs each request with the secret you set, and the format is written down here, so you can build your own receiver.

The Life Dashboard app, on Android and on iPhone, reads steps, sleep, heart rate, workouts, weight and dozens of other types from the phone and posts what changed to a URL the user enters. This repository is the specification of that request: the format, the signature and the rules a receiver follows. It describes what the apps send today.

## Who it is for

People who build their own receiver:

- a fitness app that wants a user's steps without a cloud account in between
- a script that fills a database
- a workflow in n8n or Node-RED
- a dashboard

If you only want sensors in Home Assistant or graphs in Grafana, use one of the [implementations](#implementations) instead.

## In 30 seconds

The phone makes this request. Shortened to one record:

```
POST /life-dashboard HTTP/1.1
Content-Type: application/json; charset=utf-8
X-Signature: sha256=17d8ea4e5c6aed009898a5691aec226f02de9f4ab10ba156e7b8ecc6a84c4507

{"timestamp":"2026-12-01T07:15:02Z","timezone":"Europe/Amsterdam","app_version":"1.36.0","source":"health_connect","sequence":1842,"steps":[{"count":412,"start_time":"2026-12-01T06:00:00Z","end_time":"2026-12-01T07:00:00Z","uuid":"eb52b2c4-e3f7-49f3-8f92-34ca86640305","source":"com.fitbit.FitbitMobile"}]}
```

`X-Signature` is the HMAC-SHA256 of the body, as it arrived, under the secret the user and the receiver share. Here that secret is `4f6b1c9e2a7d8053b1e6c4a97f20d3e8`. To verify:

```python
import hashlib, hmac
from typing import Optional

def signature_is_valid(secret: str, raw_body: bytes, x_signature: Optional[str]) -> bool:
    if not x_signature or not x_signature.isascii():
        return False
    expected = "sha256=" + hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, x_signature)
```

Then respond with a `2xx`, such as `200` or `204`, or `401` when it does not match. A receiver does four more things:

- It stores records keyed on `uuid`, because the same record can arrive again.
- It drops the records named in `deleted_records`.
- It ignores fields and record types it does not know.
- It stores nothing from a test ping, a request with `"test": true`.

That is the core of a receiver. The rest of the specification is the detail, and some of it matters for correct data: late payloads, sleep sessions and daily totals have rules in [Behaviour](spec/behaviour.md), and the test vectors check them.


## Documents

To write a receiver, follow the reading order in [Start here](spec/README.md#start-here): Transport, the first part of Payload, Behaviour and the Conformance list, then the record types you need, and run your code against the test vectors.

| Document | What it covers |
|---|---|
| [Overview and versioning](spec/README.md) | What the protocol is, the Conformance list and how it changes |
| [Transport](spec/transport.md) | The request, the signature, statuses and retries |
| [Payload](spec/payload.md) | Every key, type and unit |
| [Behaviour](spec/behaviour.md) | Repeats, ordering, deletions, backfill |
| [Platforms](spec/platforms.md) | Android next to iOS |
| [Exercise types](spec/exercise-types.md) | Every workout type and how Android and iOS map |
| [Security and privacy](spec/security.md) | What the signature protects, secrets, replay, health data |
| [Pairing](spec/pairing.md) | A link or QR code that hands the app your URL and secret |
| [Answers](spec/answers.md) | Optional: a signed response back to the phone |
| [JSON Schema](schema/payload.schema.json) | A schema for every request body |
| [Test vectors](vectors/) | Bodies, secrets and signatures to run your receiver against |
| [Check your receiver in CI](vectors/README.md#check-your-receiver-in-ci) | A script that posts the vectors to your running receiver, with an example workflow |

## Implementations

| Role | Project | What it does |
|---|---|---|
| Sender | [Life Dashboard app for Android](https://github.com/owen282000/life-dashboard-companion-app) | Health Connect and screen time |
| Sender | [Life Dashboard app for iPhone](https://github.com/owen282000/life-dashboard-companion-app-ios) | Apple Health |
| Receiver | [Life Dashboard for Home Assistant](https://github.com/owen282000/life-dashboard-ha) | Sensors and long-term statistics |
| Receiver | [Life Dashboard Stack](https://github.com/owen282000/life-dashboard-stack) | Postgres and Grafana, with Docker Compose or Helm |
| Receiver | [Reference receivers](receivers/) in Python and TypeScript | Small, without dependencies, tested against the vectors. A place to start your own |

Projects by others that are built on the protocol are in [ADOPTERS.md](ADOPTERS.md). Add yours with a pull request.

## Versioning

The specification follows semantic versioning: a minor version only adds optional fields, record types and values, and anything that could break a receiver is a major version. Version 1.0 describes Android app 1.36.0 and iOS app 1.15.0 and later. See [spec/README.md](spec/README.md#versioning) and the [changelog](CHANGELOG.md).

## Part of Life Dashboard

Life Dashboard is two apps, three places for the data to go and a set of cards for a Home Assistant dashboard. This protocol is what runs between the app and the place the data goes. Both apps speak it, so an Android phone and an iPhone can share one receiver.

<p align="center">
  <b>Start here: the app on your phone</b><br>
  <a href="https://github.com/owen282000/life-dashboard-companion-app"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/android-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/android-dark.png" alt="Android app: Health Connect and screen time, on Google Play and F-Droid" width="198"></picture></a>
  <a href="https://github.com/owen282000/life-dashboard-companion-app-ios"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/ios-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/ios-dark.png" alt="iPhone app: Apple Health, on the App Store, or build it yourself" width="198"></picture></a>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/arrow-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/arrow-dark.png" alt="" width="20"></picture><br>
  <sub>sends your data as</sub>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="docs/family/protocol-here-light.png"><img src="docs/family/protocol-here-dark.png" alt="Protocol, you're here: a signed JSON POST from phone to server, with a spec, a schema and test vectors" width="168"></picture>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/arrow-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/arrow-dark.png" alt="" width="20"></picture>
</p>

<p align="center">
  <b>Where the data goes</b><br>
  <a href="https://github.com/owen282000/life-dashboard-stack"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/stack-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/stack-dark.png" alt="Grafana stack: Postgres and Grafana dashboards, with Docker Compose or Helm" width="168"></picture></a>
  <a href="https://github.com/owen282000/life-dashboard-ha"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/ha-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/ha-dark.png" alt="Home Assistant: the integration, with sensors and all your history, in the Marketplace (HACS)" width="168"></picture></a>
  <a href="https://owen282000.com/life-dashboard/health-connect-webhook/"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/own-server-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/own-server-dark.png" alt="Your own server: MQTT or any webhook, such as n8n or Node-RED, guide on owen282000.com" width="168"></picture></a>
</p>

<p align="center">
  <picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/arrow-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/arrow-dark.png" alt="" width="20"></picture>
</p>

<p align="center">
  <b>Cards for your Home Assistant dashboard</b><br>
  <sub>They need Home Assistant; most work with any sensor, and the integration fills them with your history.</sub><br>
  <a href="https://github.com/owen282000/life-dashboard-sleep-card"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/sleep-card-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/sleep-card-dark.png" alt="Sleep card: one night, stage by stage" width="156"></picture></a>
  <a href="https://github.com/owen282000/life-dashboard-screen-time-card"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/screen-time-card-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/screen-time-card-dark.png" alt="Screen time cards: today, the week and the family" width="156"></picture></a>
  <a href="https://github.com/owen282000/life-dashboard-year-card"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/year-card-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/year-card-dark.png" alt="Year card: a year of any sensor, one square a day" width="156"></picture></a>
  <a href="https://github.com/owen282000/life-dashboard-activity-card"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/activity-card-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/activity-card-dark.png" alt="Activity card: daily goals, the week and your streak" width="156"></picture></a>
  <a href="https://github.com/owen282000/life-dashboard-before-bed-card"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/before-bed-card-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/before-bed-card-dark.png" alt="Before bed card: your phone in the last hour before sleep" width="156"></picture></a>
</p>

<!-- life-dashboard:built -->
## How this is built

Life Dashboard is a one-person project, and [Claude Code](https://claude.com/claude-code) writes a large part of the code. I decide what gets built, read every change before it is merged, and test it on my own phones and Home Assistant before a release. Automated checks run on every pull request, and the [AI policy](https://github.com/owen282000/life-dashboard-companion-app/blob/main/AI_POLICY.md) explains what the AI does and what I check.
<!-- /life-dashboard:built -->

## Licence

The specification text is licensed under [CC BY 4.0](LICENSE-docs). The schema, the test vectors and the code are licensed under [MIT](LICENSE).

<!-- life-dashboard:footer -->
<p align="center">
  <sub>Made by <a href="https://github.com/owen282000">Owen Vogelaar</a> for the self-hosting and quantified self crowd.</sub><br>
  <sub>Google Play and the Google Play logo are trademarks of Google LLC.</sub><br>
  <sub>Apple, the Apple logo and App Store are trademarks of Apple Inc.</sub>
</p>
<!-- /life-dashboard:footer -->
