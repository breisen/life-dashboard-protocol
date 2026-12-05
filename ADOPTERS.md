# Projects that use the protocol

The Life Dashboard apps and receivers are listed in the [README](README.md#implementations). This page is for everything else.

Anything that sends the payload, receives it or makes a pairing link counts: an app, a script, a workflow, a dashboard. It does not have to be open source, finished or large.

A project is listed only by its own maintainer, or with the maintainer's consent in the pull request. Nobody is added because their code happens to read the format.

| Project | Role | What it does with the data | Checked in CI | Since |
|---|---|---|---|---|
| *Yours* | | | | |

## How to be listed

1. **Run the checks in your CI.** Not required for a row, but it is what the "Checked in CI" column says, and what lets you say that your project [speaks the Life Dashboard Protocol 1.x](GOVERNANCE.md#the-name).
   - A receiver: [check_receiver.py](vectors/README.md#check-your-receiver-in-ci) posts the vectors to your running receiver. The recipe is below.
   - A sender: validate the bodies your tests produce against the schema, as the section "Your own payloads against the schema" of [vectors/README.md](vectors/README.md) shows.
2. **Add a row** with a pull request: the project and its link, sender or receiver, one line on what it does with the data, a link to the workflow that runs the checks, and the month you started.
3. Put the topic `life-dashboard-protocol` on your repository, so it shows up in GitHub's list as well.

### The recipe for a receiver

A workflow in your repository, with your receiver's start command in place of `./my-receiver`. `PROTOCOL` is the release you follow: the checker and the vectors at a tag never change.

```yaml
name: Life Dashboard Protocol

on: [push, pull_request]

jobs:
  protocol:
    runs-on: ubuntu-latest
    env:
      PROTOCOL: "1.2.0"
    steps:
      - uses: actions/checkout@v7
      - name: Fetch the checker and the vectors
        run: |
          raw=https://raw.githubusercontent.com/owen282000/life-dashboard-protocol
          curl -fsSL -o check_receiver.py "$raw/$PROTOCOL/vectors/check_receiver.py"
          curl -fsSL -o payloads.json "$raw/$PROTOCOL/vectors/payloads.json"
      - name: Check the receiver against the MUST cases
        run: python3 check_receiver.py --start "./my-receiver --port {port}" --vectors payloads.json
```

The checker starts your receiver once per test secret, with `LIFE_DASHBOARD_SECRET` set to it and `{port}` replaced by a free port, and stops it afterwards. It needs Python 3.11 or newer and nothing else. `--level should` adds the SHOULD cases.

It checks the status of every response. It cannot see what your receiver stores, so compare the `state` of each case in your own tests too, as [vectors/README.md](vectors/README.md) shows under "Using them".

A receiver that is a workflow in Node-RED or n8n can start from the [examples](examples/).
