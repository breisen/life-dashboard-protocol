<p align="center">
  <img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/readme-icon-256.png" alt="Life Dashboard icon" width="128" height="128">
</p>

<h1 align="center">Life Dashboard Protocol</h1>

<p align="center">
  <b>How a phone sends its health data and screen time to your own server: one signed JSON POST, written down so you can build on it.</b><br>
  From Health Connect on Android and Apple Health on iPhone, to any HTTPS endpoint.
</p>

<p align="center">
  <a href="CHANGELOG.md"><img src="https://img.shields.io/badge/Spec-1.3.0-30b77e" alt="Specification version 1.3.0"></a>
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
  &nbsp;·&nbsp;
  <a href="examples/">Examples</a>
  &nbsp;·&nbsp;
  <a href="#why-a-protocol-and-how-it-compares">Compare</a>
</p>

<!-- life-dashboard:nav -->
<p align="center">
  <sub>Life Dashboard: <a href="https://github.com/owen282000/life-dashboard-companion-app">Android app</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-companion-app-ios">iPhone app</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-ha">Home Assistant integration</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-stack">Grafana stack</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-sleep-card">Sleep card</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-screen-time-card">Screen time cards</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-year-card">Year card</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-activity-card">Activity card</a> &nbsp;·&nbsp; <a href="https://github.com/owen282000/life-dashboard-before-bed-card">Before bed card</a> &nbsp;·&nbsp; <b>Protocol</b></sub>
</p>
<!-- /life-dashboard:nav -->

Your health data is on your phone. This protocol takes it from there straight to a server you run, with no service in between. The phone signs each request with the secret you set, and the format is written down here, so you can build your own receiver.

The Life Dashboard app, on Android and on iPhone, reads steps, sleep, heart rate, workouts, weight and dozens of other types from the phone and posts what changed to a URL the user enters. This repository is the specification of that request: the format, the signature and the rules a receiver follows. It describes what the apps send today, and it leads them: an app sends a field only after a release here describes it. It is not theirs alone: any app may send it under its own `source`, and anyone may propose a field or a record type. [GOVERNANCE.md](GOVERNANCE.md) says how that is decided and what stays stable.

## Who it is for

People who build their own receiver:

- a fitness app that wants a user's steps without a cloud account in between
- a script that fills a database
- a workflow in n8n or Node-RED
- a dashboard

And people who build a sender: an app that reads health data on a phone, a watch or a scale, and wants to reach every receiver that speaks the protocol without an integration for each. A sender that is not a Life Dashboard app names itself in `source` and follows the sender rules in the [Conformance](spec/README.md#conformance) list. It is as welcome as a receiver.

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

### Send it yourself with curl

To try a receiver without a phone, sign that body with `openssl` and post it with `curl`. The signature it prints is the `X-Signature` of the request above:

```sh
SECRET='4f6b1c9e2a7d8053b1e6c4a97f20d3e8'
BODY='{"timestamp":"2026-12-01T07:15:02Z","timezone":"Europe/Amsterdam","app_version":"1.36.0","source":"health_connect","sequence":1842,"steps":[{"count":412,"start_time":"2026-12-01T06:00:00Z","end_time":"2026-12-01T07:00:00Z","uuid":"eb52b2c4-e3f7-49f3-8f92-34ca86640305","source":"com.fitbit.FitbitMobile"}]}'

SIGNATURE=$(printf '%s' "$BODY" | openssl dgst -sha256 -hmac "$SECRET" | sed 's/^.* //')
echo "$SIGNATURE"    # 17d8ea4e5c6aed009898a5691aec226f02de9f4ab10ba156e7b8ecc6a84c4507

curl -i http://127.0.0.1:8765/ \
  -H 'Content-Type: application/json' \
  -H "X-Signature: sha256=$SIGNATURE" \
  --data-binary "$BODY"
```

- `printf '%s'` and not `echo`: the signature covers the exact bytes of the body, and `echo` adds a line break to them.
- `--data-binary` and not `-d`: `-d` takes line breaks out of a body, and then the bytes that arrive are not the bytes that were signed.
- `-hmac` takes the secret as text, as the protocol does. A secret that looks like hex is not decoded.
- A receiver answers `200` or `204`. Change one character of the body or of the secret, and it answers `401`.

Something to post to: `LIFE_DASHBOARD_SECRET=4f6b1c9e2a7d8053b1e6c4a97f20d3e8 python3 receivers/python/receiver.py --host 127.0.0.1` starts the Python [reference receiver](receivers/) on port 8765. [examples/curl](examples/curl/) holds these steps as a script, and CI runs it against that receiver. The body is the Android app's, with its `source`; a sender of your own names itself in `source`, see [Who it is for](#who-it-is-for).


## Documents

To write a receiver, follow the reading order in [Start here](spec/README.md#start-here): Transport, the first part of Payload, Behaviour and the Conformance list, then the record types you need, and run your code against the test vectors.

| Document | What it covers |
|---|---|
| [Overview and versioning](spec/README.md) | What the protocol is, the Conformance list and how it changes |
| [Transport](spec/transport.md) | The request, the signature, statuses and retries |
| [Payload](spec/payload.md) | Every key, type and unit |
| [Behaviour](spec/behaviour.md) | Repeats, ordering, deletions, backfill |
| [Platforms](spec/platforms.md) | Android next to iOS |
| [Exercise types](spec/exercise-types.md) | One canonical name per workout type, and what Android and iOS send for it |
| [Security and privacy](spec/security.md) | What the signature protects, secrets, replay, health data |
| [Pairing](spec/pairing.md) | A link or QR code that hands the app your URL and secret |
| [Answers](spec/answers.md) | Optional: a signed response back to the phone |
| [JSON Schema](schema/payload.schema.json) | A schema for every request body |
| [Test vectors](vectors/) | Bodies, secrets and signatures to run your receiver against |
| [Check your receiver in CI](vectors/README.md#check-your-receiver-in-ci) | A script that posts the vectors to your running receiver, with an example workflow |
| [Examples](examples/) | A signed request with `curl`, a Node-RED flow, an n8n workflow and the reference receiver as a container image |
| [Governance](GOVERNANCE.md) | Who decides, how to propose a field, and what 1.x promises |

## Implementations

| Role | Project | What it does |
|---|---|---|
| Sender | [Life Dashboard app for Android](https://github.com/owen282000/life-dashboard-companion-app) | Health Connect and screen time |
| Sender | [Life Dashboard app for iPhone](https://github.com/owen282000/life-dashboard-companion-app-ios) | Apple Health |
| Receiver | [Life Dashboard for Home Assistant](https://github.com/owen282000/life-dashboard-ha) | Sensors and long-term statistics |
| Receiver | [Life Dashboard Stack](https://github.com/owen282000/life-dashboard-stack) | Postgres and Grafana, with Docker Compose or Helm |
| Receiver | [Reference receivers](receivers/) in Python and TypeScript | Small, without dependencies, tested against the vectors. A place to start your own |
| Forwarder | [Node-RED flow and n8n workflow](examples/) | Check the signature, answer, and hand the payload to your own nodes. They store nothing themselves |

The Python reference receiver also runs as a container, from release 1.2.0 on. [examples/docker](examples/docker/) has the details:

```sh
export LIFE_DASHBOARD_SECRET="$(openssl rand -hex 32)"    # the app needs the same one
docker run -d -e LIFE_DASHBOARD_SECRET -p 127.0.0.1:8765:8765 -v life-dashboard-data:/data ghcr.io/owen282000/life-dashboard-protocol-receiver:1
```

The port is published on the loopback address only. Docker publishes a port past a host firewall such as ufw, so `-p 8765:8765` would put the receiver on every network the machine is on, without TLS. Put a reverse proxy with a certificate in front of it.

Projects by others that are built on the protocol are in [ADOPTERS.md](ADOPTERS.md). Add yours with a pull request. Every sender in this table is a Life Dashboard app: there is no sender by someone else yet, and the first one is welcome.

## Why a protocol, and how it compares

Several projects move health data from a phone to a server of your own, and each has its own documented format. This repository is a format without an app attached to it: a specification with numbered requirements, a schema, test vectors that say what a receiver holds afterwards, a written promise about what can change within 1.x, and room for senders and receivers by other people. Whether you need that depends on what you build.

The table says what each project's own documentation states, read on 5 December 2026. "Not described" means that documentation does not mention it, not that it cannot be done. A correction is welcome as an issue or a pull request.

| | What it is | Published format | Request signing | Deletions | History | Platforms | Tests for implementers |
|---|---|---|---|---|---|---|---|
| **Life Dashboard Protocol** | A specification for a signed JSON `POST` from a phone app to a server the user runs | Specification under CC BY 4.0 with a JSON Schema, versioned with semver | HMAC-SHA256 over the body, in `X-Signature` | `deleted_records`, by `uuid` | A backfill of 30 days to 5 years or everything, in windows of 72 hours | Android (Health Connect) and iPhone (Apple Health) | Vectors with the expected status and stored state, and a script that posts them to a running receiver |
| **Health Auto Export**, JSON export | The JSON an app for iPhone and iPad sends to a REST API, among other destinations | Described per data type in the app's Help Center, in a Version 1 and a Version 2 | Not described. Custom HTTP headers, such as a bearer token | Not described | A manual upload between a start and an end date. Automations send a period, such as since the last sync or the previous 7 days | iPhone and iPad (Apple Health) | Not described |
| **HC Webhook** | The JSON `POST`, or Protobuf over gRPC, an open source Android app sends to webhooks | Field tables and a `.proto` file (`hcwebhook.v1`) in the repository. Field names and units follow the app version | "No built-in signature scheme". Custom headers | A `deleted` list, by Health Connect record id | A rolling 48 hours, plus records edited or written later. A chosen time range reads that whole range | Android (Health Connect). Its README also links an iPhone app. The format reference is written for the Android app | Example gRPC servers in four languages |
| **Open Wearables** | A self-hosted platform: a server and a database that collect from cloud providers and, through its SDKs, from phones, and serve the data through one REST API | An OpenAPI document of its API, MIT licence. Phone data goes to an endpoint of that platform | Phone uploads carry an access token. The webhooks it sends out are signed | Not described for phone uploads | The SDK setting `syncDaysBack`, with 0 for everything. Health Connect goes back 30 days | Android (Health Connect, Samsung Health) and iPhone (Apple Health), next to cloud providers | Not described |
| **Home Assistant app**, health sensors | Sensors in the official Home Assistant app, sent to Home Assistant | Not a format for other receivers | Not applicable | Not applicable: a sensor holds its latest value | No past data: a sensor reports a total since midnight, the most recent reading or last night | Android (Health Connect) and iPhone and iPad (Apple Health) | Not applicable |
| **Open mHealth** and **IEEE 1752.1** | A data format: JSON schemas for single measures. IEEE 1752.1-2021 standardises those for metadata, sleep and physical activity | Schemas under Apache-2.0, and an IEEE standard | Not part of the schemas. Open mHealth's data point API uses OAuth 2.0 | The data point API can delete a data point | Not covered | Not tied to a platform | Sample data that must pass or fail each schema, with a validator |

Sources:

- Health Auto Export: [export format](https://help.healthyapps.dev/en/health-auto-export/export-format), [REST API automation](https://help.healthyapps.dev/en/health-auto-export/automations/rest-api) and its [documentation repository](https://github.com/Lybron/health-auto-export)
- HC Webhook: [docs/webhook.md](https://github.com/mcnaveen/health-connect-webhook/blob/main/docs/webhook.md) and the [README](https://github.com/mcnaveen/health-connect-webhook#readme)
- Open Wearables: the [README](https://github.com/the-momentum/open-wearables#readme), [mobile SDK](https://docs.openwearables.io/sdk), [SDK integration](https://docs.openwearables.io/sdk/integration), [historical data](https://docs.openwearables.io/providers/historical-data) and [webhooks](https://docs.openwearables.io/api-reference/guides/webhooks)
- Home Assistant app: [sensors](https://companion.home-assistant.io/docs/core/sensors/), under Apple Health sensors and Health Connect sensors
- Open mHealth and IEEE 1752.1: the [schema repository](https://github.com/openmhealth/schemas), [IEEE 1752.1-2021](https://standards.ieee.org/ieee/1752.1/6982/), the [IEEE 1752 repository](https://opensource.ieee.org/omh/1752) and the [data point API](https://github.com/openmhealth/omh-dsu-ri#readme)

Where the others are ahead:

- **Health Auto Export** exports data this protocol has no record type for, such as ECG, medications, symptoms, State of Mind and workout routes.
- **HC Webhook** can also deliver as Protobuf over gRPC, and can serve the data from the phone over a local HTTP API.
- **Open Wearables** also collects from cloud accounts such as Garmin, Oura and Whoop, and it stores and serves the data. This protocol is only the delivery from a phone.
- **The Home Assistant app** needs no second app and no receiver. When the latest value per sensor is enough, it is already there.
- **IEEE 1752.1** is a standard of a standards body. This protocol has one editor, see [GOVERNANCE.md](GOVERNANCE.md). The standard also answers another question: how a measure is written down, not how it travels.

This protocol is new: 1.0.0 is from 4 December 2026, and [ADOPTERS.md](ADOPTERS.md) lists no project by others yet.

## Versioning

The specification follows semantic versioning: a patch version changes no rule, a minor version adds optional fields, record types and values, and anything that could break a receiver is a major version. `main` holds the released version plus the draft of the next one; build against the [latest release](https://github.com/owen282000/life-dashboard-protocol/releases/latest). A minor version adds or sharpens a requirement only where the known implementations already meet it, where it comes with something new and optional, or as a security fix that the changelog names. Version 1.0 describes Android app 1.36.0 and iOS app 1.15.0 and later. See [spec/README.md](spec/README.md#versioning) and the [changelog](CHANGELOG.md).

What 1.x promises is in [GOVERNANCE.md](GOVERNANCE.md#what-1x-promises): no breaking change within 1.x, a 2.0 announced at least 6 months ahead, and security fixes for the latest 1.x.

## Questions and proposals

- A question, or an idea that is not a proposal yet: [Discussions](https://github.com/owen282000/life-dashboard-protocol/discussions).
- A field or a record type you want, for the Life Dashboard apps or for a sender of your own: [propose it](https://github.com/owen282000/life-dashboard-protocol/issues/new?template=proposal.yml).
- An app or a receiver that does something else than the text says, or a problem in the text: [open an issue](https://github.com/owen282000/life-dashboard-protocol/issues/new/choose).
- How to contribute: [CONTRIBUTING.md](CONTRIBUTING.md).

## Part of Life Dashboard

Life Dashboard is two apps, three places for the data to go and a set of cards for a Home Assistant dashboard. This protocol is what runs between the app and the place the data goes: a signed HTTP request, to each of the three. Both apps speak it, so an Android phone and an iPhone can share one receiver. The apps can also publish to an MQTT broker, which the card for your own server names; MQTT is not part of this protocol.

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
  <a href="https://owen282000.com/life-dashboard/health-connect-webhook/"><picture><source media="(prefers-color-scheme: light)" srcset="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/own-server-light.png"><img src="https://raw.githubusercontent.com/owen282000/life-dashboard-ha/main/docs/family/own-server-dark.png" alt="Your own server: any webhook over HTTP, such as n8n or Node-RED, which is this protocol, or MQTT, which is not; guide on owen282000.com" width="168"></picture></a>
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
