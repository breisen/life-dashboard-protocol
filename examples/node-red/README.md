# Node-RED flow

[flow.json](flow.json) is a forwarder for the Life Dashboard Protocol: it checks a request, answers it, and hands the verified payload to your own nodes. It stores nothing, so it is not a receiver, see [Forwarders, not receivers](../README.md#forwarders-not-receivers).

It is a flow of four nodes: an HTTP In node on `POST /life-dashboard`, a Function node that checks `X-Signature`, an HTTP Response node, and a Debug node where your own nodes go. It needs Node-RED 4.1 or newer and no extra nodes.

## The raw body

The HTTP In node parses a JSON body and gives the flow an object. The signature covers the bytes as they arrived. An object written out again has another key order and other number formats, so a signature computed over it does not match.

The HTTP In node of this flow has **Do not parse request body** ticked. With it, `msg.payload` is a Buffer that holds the body byte for byte, and the Function node computes the HMAC over that Buffer before it parses anything. The option exists from Node-RED 4.1. When the Function node gets anything but a Buffer, it answers `500` and logs why, and accepts nothing.

## Use it

1. In Node-RED: menu, **Import**, select `flow.json`, **Deploy**.
2. Give Node-RED the secret as the environment variable `LIFE_DASHBOARD_SECRET`, for example `docker run -e LIFE_DASHBOARD_SECRET=... nodered/node-red`. Or set it for this flow alone: double-click the flow's tab, **Environment Variables**, add `LIFE_DASHBOARD_SECRET`. Without a secret the flow answers `500` to everything.
3. Give the phone an address that reaches this path and nothing else, see [The address](#the-address). In the app, add `https://<your proxy>/life-dashboard` with the same secret, and send a test.
4. Put your own nodes next to the Debug node, or in its place.

A secret of 64 hex characters: `openssl rand -hex 32`.

## The address

Node-RED serves the paths of HTTP In nodes on the same port as its editor, `1880`. Do not give the phone, or anything else, that port as it is: whoever reaches port `1880` reaches the editor, and the editor can read and change every flow and run code on the machine. The signature protects this one path, not the port.

- **A reverse proxy in front, which passes only this path on.** Let it listen on https on a port of its own and forward `/life-dashboard`, and nothing else, to `http://127.0.0.1:1880/life-dashboard`. Bind Node-RED to the loopback address (`uiHost: "127.0.0.1"` in `settings.js`, or `-p 127.0.0.1:1880:1880` for a container), so that port `1880` is not reachable from the network at all. Set a body limit of 10 MB or more in the proxy.
- **And a password on the editor.** Set `adminAuth` in `settings.js`, as [Securing Node-RED](https://nodered.org/docs/user-guide/runtime/securing-node-red) describes. HTTP In nodes are not behind `adminAuth`, so the flow keeps working, with `X-Signature` as its check.
- **Or a Node-RED of its own for this flow, without an editor.** With `httpAdminRoot: false` in `settings.js` the editor is not served at all, and the port holds only the paths of the flows. It still belongs behind https.

With Caddy, the whole proxy is:

```
health.example.org {
    handle /life-dashboard {
        request_body {
            max_size 32MB
        }
        reverse_proxy 127.0.0.1:1880
    }
    handle {
        respond 404
    }
}
```

## What comes out

| Output | When | What |
|---|---|---|
| 1, to your nodes | A payload with a valid signature that is not a test ping | `msg.payload` is the payload as an object, `msg.source` its `source`, `msg.counts` the number of records per key |
| 2, to the HTTP Response node | Always | `200`, or `401` for a missing or wrong signature, `400` for a body that is not a JSON object as every receiver reads one or has another major `protocol`, `500` when the flow is not set up |

A body gets `400` when it is not valid UTF-8, not JSON, not an object, nested deeper than 64 levels, or holds a number that fits no double (`1e400`), half a surrogate pair in a string (`"\ud800"`) or the same name twice in one object. `JSON.parse` alone takes the last four, and a flow behind it would store `null`, text that cannot be written, or another value than the next program reads. See [Parsing the body](../../spec/transport.md#parsing-the-body).

The Function node loads Node's own `crypto` module on its **Setup** tab. That needs `functionExternalModules`, which is on in Node-RED's default settings file.

## The Debug node shows counts, not health data

The Debug sidebar shows what a Debug node gets to everyone who can open the editor, and keeps it there. The Debug node of this flow is set to `msg.counts`: the number of records per key, such as `{"steps": 3, "sleep": 1}`, never the values. Leave it that way. When you need to look at a payload while you build, point a Debug node at `msg.payload` for that moment, and set it back or switch it off before real data arrives.

## Left to you

- **Storing.** The flow checks and answers. Records arrive again, so key what you store on `uuid`, apply `deleted_records` first, and order what arrives late. See [behaviour.md](../../spec/behaviour.md). With a store behind it that does this, the two together are a receiver.
- **A size limit.** With body parsing off, Node-RED reads a body of any size. Set a limit in the proxy in front of it, of 10 MB or more: a backfill payload can be several megabytes.
- **One phone per address.** `sequence` counts per install. Import the flow once per phone, each with its own path and secret.

Checked as a forwarder, on status only, with Node-RED 5.0.10 against every case of the [vectors](../../vectors/README.md), see [How they are checked](../README.md#how-they-are-checked).
