# Node-RED flow

[flow.json](flow.json) is a flow of four nodes: an HTTP In node on `POST /life-dashboard`, a Function node that checks `X-Signature`, an HTTP Response node, and a Debug node where your own nodes go. It needs Node-RED 4.1 or newer and no extra nodes.

## The raw body

The HTTP In node parses a JSON body and gives the flow an object. The signature covers the bytes as they arrived. An object written out again has another key order and other number formats, so a signature computed over it does not match.

The HTTP In node of this flow has **Do not parse request body** ticked. With it, `msg.payload` is a Buffer that holds the body byte for byte, and the Function node computes the HMAC over that Buffer before it parses anything. The option exists from Node-RED 4.1. When the Function node gets anything but a Buffer, it answers `500` and logs why, and accepts nothing.

## Use it

1. In Node-RED: menu, **Import**, select `flow.json`, **Deploy**.
2. Give Node-RED the secret as the environment variable `LIFE_DASHBOARD_SECRET`, for example `docker run -e LIFE_DASHBOARD_SECRET=... nodered/node-red`. Or set it for this flow alone: double-click the flow's tab, **Environment Variables**, add `LIFE_DASHBOARD_SECRET`. Without a secret the flow answers `500` to everything.
3. In the app, add the address `http://<your Node-RED>:1880/life-dashboard` with the same secret, and send a test. Anything reachable from outside your network belongs behind https.
4. Replace the Debug node with your own nodes.

A secret of 64 hex characters: `openssl rand -hex 32`.

## What comes out

| Output | When | What |
|---|---|---|
| 1, to your nodes | A payload with a valid signature that is not a test ping | `msg.payload` is the payload as an object, `msg.source` its `source` |
| 2, to the HTTP Response node | Always | `200`, or `401` for a missing or wrong signature, `400` for a body that is not a JSON object or has another major `protocol`, `500` when the flow is not set up |

The Function node loads Node's own `crypto` module on its **Setup** tab. That needs `functionExternalModules`, which is on in Node-RED's default settings file.

## Left to you

- **Storing.** The flow checks and answers. Records arrive again, so key what you store on `uuid`, and apply `deleted_records` first. See [behaviour.md](../../spec/behaviour.md).
- **A size limit.** With body parsing off, Node-RED reads a body of any size. Set a limit in the proxy in front of it, of 10 MB or more: a backfill payload can be several megabytes.
- **One phone per address.** `sequence` counts per install. Import the flow once per phone, each with its own path and secret.

Checked with Node-RED 5.0.10 against every case of the [vectors](../../vectors/README.md), see [How they are checked](../README.md#how-they-are-checked).
