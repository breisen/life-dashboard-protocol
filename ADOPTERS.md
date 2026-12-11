# Projects that use the protocol

The Life Dashboard apps and receivers are listed in the [README](README.md#implementations). This page is for everything else.

Anything that sends the payload, receives it, forwards it or makes a pairing link counts: an app, a script, a workflow, a dashboard. It does not have to be open source, finished or large.

A project is listed only by its own maintainer, or with the maintainer's consent in the pull request. Nobody is added because their code happens to read the format.

| Project | Role | What it does with the data | Checked in CI | Since |
|---|---|---|---|---|
| [FitPath](https://github.com/LuckyTriple7/fitpath) | Receiver | A self-hosted weight loss app (PWA) that turns steps, workouts, weight and body fat from the phone into its own points, with deletions and backfill | The MUST cases of 1.3.0, status only: [tests/test_protocol.py](https://github.com/LuckyTriple7/fitpath/blob/main/tests/test_protocol.py) in [Tests und Image](https://github.com/LuckyTriple7/fitpath/actions/workflows/image.yml) | December 2026 |
| [Sanguity](https://github.com/sanguity/sanguity) | Receiver | A self-hosted personal health record that keeps vitals, sleep, workouts, body measurements and glucose from either phone next to lab results, in charts and daily summaries, with an upload secret per profile and HRV from an iPhone (SDNN) kept apart from Android (RMSSD) | Not yet | December 2026 |
| *Yours* | | | | |

## How to be listed

1. **Run the checks in your CI.** Not required for a row, but it is what the "Checked in CI" column says, and what lets you say that your project [speaks the Life Dashboard Protocol 1.x](GOVERNANCE.md#the-name).
   - A receiver: [check_receiver.py](vectors/README.md#check-your-receiver-in-ci) posts the vectors to your receiver and compares what it stores. The statement and the badge take a run on **status and storage** in which every MUST case passes: the run ends with `Result: status and storage. This receiver passes the MUST cases`. A run on status only does not: most cases differ in what is held afterwards, not in the status. The recipe is below.
   - A forwarder, which checks a request and hands the payload on without storing it, such as a workflow in Node-RED or n8n: it passes the checker on status only, and that is what it says. It is listed as a forwarder, and the badge is not for a forwarder by itself. Together with the store behind it, it is a receiver once the two pass on status and storage.
   - A sender: [check_sender.py](vectors/README.md#check-your-sender) on a request your tests capture, and the bodies they produce against the schema, as the section "Your own payloads against the schema" of [vectors/README.md](vectors/README.md) shows.
2. **Add a row** with a pull request: the project and its link, sender, receiver or forwarder, one line on what it does with the data, a link to the workflow that runs the checks with the kind of run it is (status and storage, or status only), and the month you started.
3. Put the topic `life-dashboard-protocol` on your repository, so it shows up in GitHub's list as well.

### The recipe for a receiver

A workflow in your repository, with your receiver's start command in place of `./my-receiver`, and a command of your own in place of `./my-receiver --dump` that prints what it holds. `PROTOCOL` is the release you follow: the checker and the vectors at a tag never change.

```yaml
name: Life Dashboard Protocol

on: [push, pull_request]

jobs:
  protocol:
    runs-on: ubuntu-latest
    env:
      PROTOCOL: "1.3.0"
    steps:
      - uses: actions/checkout@v7
      - name: Fetch the checker and the vectors
        run: |
          raw=https://raw.githubusercontent.com/owen282000/life-dashboard-protocol
          curl -fsSL -o check_receiver.py "$raw/$PROTOCOL/vectors/check_receiver.py"
          curl -fsSL -o payloads.json "$raw/$PROTOCOL/vectors/payloads.json"
      - name: Check the receiver against the MUST cases, on status and on what it stores
        run: >
          python3 check_receiver.py --vectors payloads.json
          --start "./my-receiver --port {port} --db {dir}/db"
          --state-command "./my-receiver --db {dir}/db --dump"
```

The checker starts your receiver fresh for every case, with `LIFE_DASHBOARD_SECRET` set to the secret of that case, `{port}` replaced by a free port and `{dir}` by an empty directory, and stops it afterwards. After the requests of a case it runs the state command, which prints what the receiver holds as JSON: `records` by type and `uuid`, `days` by key and `date`, `buckets` by type and `bucket_start`, or the part of those your receiver keeps. [vectors/README.md](vectors/README.md#what-the-receiver-stores) has the details. It needs Python 3.11 or newer and nothing else. `--level should` adds the SHOULD cases.

Without `--state-command` the same checker checks status only. That is the run for a forwarder, and it says so in its last line. It does not show that a receiver conforms.

A forwarder as a workflow in Node-RED or n8n can start from the [examples](examples/).
