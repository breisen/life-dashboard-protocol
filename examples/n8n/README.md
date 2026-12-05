# n8n workflow

[workflow.json](workflow.json) is a forwarder for the Life Dashboard Protocol: it checks a request, answers it, and hands the verified payload to your own nodes. It stores nothing, so it is not a receiver, see [Forwarders, not receivers](../README.md#forwarders-not-receivers).

It is a workflow of five nodes: a Webhook node on `POST /webhook/life-dashboard`, a Crypto node that makes the HMAC, a Code node that compares it with `X-Signature`, a Respond to Webhook node, and a Code node that hands the verified payload on. Your own nodes go after the last one.

## The raw body

The Webhook node parses a JSON body and gives the workflow `$json.body`. The signature covers the bytes as they arrived. An object written out again has another key order and other number formats, so a signature computed over it does not match.

The Webhook node of this workflow has the option **Raw Body** on. With it, the item also carries the body byte for byte, as the binary property `data`. The Crypto node has **Binary File** on and makes the HMAC-SHA256 of that property. The Code node compares `sha256=` plus that hex with the header, every character whatever the first difference is, and only then parses the body, from the same bytes.

The secret is in an n8n credential, so it is not in the workflow and not in an export of it.

## Use it

1. In n8n: **Create workflow**, then **Import from file** in the menu, and select `workflow.json`.
2. Open the node **HMAC-SHA256 of the raw body**, create a credential of the type **Crypto** and put your secret in **Hmac Secret**.
3. Publish the workflow (older versions say Activate). The address is `https://<your n8n>/webhook/life-dashboard`.
4. In the app, add that address with the same secret, and send a test.

A secret of 64 hex characters: `openssl rand -hex 32`.

## What comes out

The last node, **Verified payload: your nodes go after this**, gives one item per payload with a valid signature that is not a test ping. Its JSON is the payload as the phone sent it. For a refused request and for a test ping it gives no item, so nothing after it runs.

| Status | When |
|---|---|
| `200` | A valid signature |
| `401` | A missing or wrong signature |
| `400` | A signed body that is not a JSON object as every receiver reads one, or has another major `protocol`: invalid UTF-8, nesting deeper than 64 levels, a number that fits no double (`1e400`), half a surrogate pair in a string (`"\ud800"`), the same name twice in one object. n8n's own parser takes the last four, so the Code node checks them, see [Parsing the body](../../spec/transport.md#parsing-the-body) |
| `422` | n8n's own answer to a body sent as `application/json` that is not JSON, before the workflow runs, signed or not |
| `500` | The workflow failed, for example without a credential. The phone keeps the payload and tries again |

## Left to you

- **Storing.** The workflow checks and answers. Records arrive again, so key what you store on `uuid`, apply `deleted_records` first, and order what arrives late. See [behaviour.md](../../spec/behaviour.md). With a store behind it that does this, the two together are a receiver.
- **The execution history.** n8n can keep the data of every execution, and here that is health data. This workflow is set to not save successful executions. Failed ones are kept the way your instance is set up.
- **The size limit.** n8n accepts 16 MB per request by default (`N8N_PAYLOAD_SIZE_MAX`), which is enough.
- **One phone per address.** `sequence` counts per install. Import the workflow once per phone, each with its own path and credential.

Checked as a forwarder, on status only, with n8n 2.41.6 against the cases of the [vectors](../../vectors/README.md): all but the two bodies that n8n itself answers with `422`, see [How they are checked](../README.md#how-they-are-checked).
