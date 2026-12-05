#!/usr/bin/env node
// A forwarder check: runs the JavaScript of the Node-RED flow and the n8n workflow against every
// request in vectors/payloads.json and every body in vectors/malformed.json, without Node-RED or
// n8n. Node.js 22 or newer, no packages.
//
//     node examples/check_examples.mjs
//
// Both examples are forwarders: they check a request, answer it and hand the payload on, and
// store nothing. So this checks what binds a forwarder: the status each example answers, that a
// verified payload is handed on as it arrived, and that nothing is handed on from a refused
// request or a test ping. It also checks that both files still ask their tool for the raw body,
// and that the Node-RED Debug node shows counts and never the payload. It says nothing about
// storage, which is what a receiver is checked on. It does not start the tools: the READMEs say
// how they were run against vectors/check_receiver.py.

import assert from "node:assert/strict";
import crypto from "node:crypto";
import { readFileSync } from "node:fs";
import util from "node:util";

const root = new URL("..", import.meta.url);
const read = (path) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const vectors = read("vectors/payloads.json");
const malformed = read("vectors/malformed.json");
const AsyncFunction = (async () => {}).constructor;

// The bytes of a request. A vector whose body this script cannot read is skipped, not failed.
function bytes(request) {
    if (typeof request.body === "string") return Buffer.from(request.body, "utf8");
    if (typeof request.body_base64 === "string") return Buffer.from(request.body_base64, "base64");
    if (typeof request.body_hex === "string") return Buffer.from(request.body_hex, "hex");
    return null;
}

function parsed(raw) {
    try {
        return JSON.parse(new util.TextDecoder("utf-8", { fatal: true }).decode(raw));
    } catch {
        return undefined;
    }
}

// Node-RED: the Function node, with the msg an HTTP In node makes when it does not parse the body.
const flow = read("examples/node-red/flow.json");
const httpIn = flow.find((node) => node.type === "http in");
const verify = flow.find((node) => node.type === "function");
assert.equal(httpIn.method, "post");
assert.equal(httpIn.skipBodyParsing, true, 'the HTTP In node must have "Do not parse request body" on');
assert.deepEqual(verify.libs, [{ var: "crypto", module: "crypto" }]);
// The Debug sidebar is open to everyone who can open the editor: it gets the counts, not the health data.
for (const debug of flow.filter((node) => node.type === "debug")) {
    assert.equal(debug.complete, "counts", "a Debug node must show msg.counts, never the payload");
}
const nodeRedFunction = new Function("msg", "env", "node", "crypto", "util", "Buffer", verify.func);

function nodeRed(secret, raw, signature) {
    const headers = signature === null ? {} : { "x-signature": signature };
    const msg = { _msgid: "1", payload: raw, req: { headers }, res: {} };
    const errors = [];
    const [onward, response] = nodeRedFunction(msg, { get: () => secret }, { error: (text) => errors.push(text) }, crypto, util, Buffer);
    assert.deepEqual(errors, []);
    assert.deepEqual(response.payload, {});
    if (onward !== null) {
        const counts = Object.fromEntries(Object.entries(onward.payload).filter(([, value]) => Array.isArray(value)).map(([key, value]) => [key, value.length]));
        assert.deepEqual(onward.counts, counts);
    }
    return { status: response.statusCode, onward: onward === null ? undefined : onward.payload };
}

// n8n: the two Code nodes, with the items the Webhook and Crypto nodes make before them.
const workflow = read("examples/n8n/workflow.json");
const byType = (type) => workflow.nodes.filter((node) => node.type === `n8n-nodes-base.${type}`);
const [webhook] = byType("webhook");
const [hmac] = byType("crypto");
const [compare, handOn] = byType("code");
assert.equal(webhook.parameters.httpMethod, "POST");
assert.equal(webhook.parameters.options.rawBody, true, 'the Webhook node must have "Raw Body" on');
assert.equal(webhook.parameters.responseMode, "responseNode");
assert.deepEqual(
    { ...hmac.parameters },
    { action: "hmac", binaryData: true, binaryPropertyName: "data", type: "SHA256", dataPropertyName: "expected_hmac", encoding: "hex" },
);
assert.equal(hmac.credentials.crypto.id, "", "the workflow must not point at a credential of one installation");
const compareCode = new AsyncFunction("$input", "$", compare.parameters.jsCode);
const handOnCode = new AsyncFunction("$input", handOn.parameters.jsCode);

async function n8n(secret, raw, signature) {
    const headers = signature === null ? {} : { "x-signature": signature };
    // What the Crypto node does with the binary property and the secret of its credential.
    const expected_hmac = crypto.createHmac("SHA256", secret).update(raw).digest("hex");
    const fromWebhook = { json: { headers }, binary: { data: { data: raw.toString("base64") } } };
    const fromCrypto = { json: { headers, expected_hmac } };
    const lookup = (name) => {
        assert.equal(name, webhook.name);
        return { first: () => fromWebhook };
    };
    const items = await compareCode({ first: () => fromCrypto }, lookup);
    assert.equal(items.length, 1);
    const onward = await handOnCode({ all: () => items });
    assert.ok(onward.length <= 1);
    return { status: items[0].json.status, onward: onward.length ? onward[0].json : undefined };
}

let requests = 0;
const skipped = [];
for (const example of [nodeRed, n8n]) {
    for (const testCase of vectors.cases) {
        for (const [index, request] of testCase.requests.entries()) {
            const where = `${example.name}, ${testCase.name}, request ${index + 1}`;
            const raw = bytes(request);
            const expected = request.expect?.status;
            if (raw === null || ![200, 400, 401].includes(expected)) {
                skipped.push(where);
                continue;
            }
            const { status, onward } = await example(testCase.secret, raw, request.signature);
            assert.equal(status, expected, where);
            const body = parsed(raw);
            if (status === 200 && body.test !== true) {
                assert.deepEqual(onward, body, `${where}: the payload is handed on as it arrived`);
            } else {
                assert.equal(onward, undefined, `${where}: nothing is handed on`);
            }
            requests += 1;
        }
    }
}

// The bodies no sender writes: a forwarder reads a body as strictly as a receiver does (R29, R39),
// so it answers each with the same status and hands nothing on from one it refuses.
let bodies = 0;
for (const example of [nodeRed, n8n]) {
    for (const [index, request] of malformed.requests.entries()) {
        const where = `${example.name}, malformed.json body ${index}: ${request.about}`;
        const raw = bytes(request);
        const { status, onward } = await example(malformed.secret, raw, request.signature);
        assert.equal(status, request.status, where);
        const body = parsed(raw);
        if (status === 200 && body.test !== true) assert.deepEqual(onward, body, `${where}: the payload is handed on as it arrived`);
        else assert.equal(onward, undefined, `${where}: nothing is handed on`);
        bodies += 1;
    }
}

// Not in the vectors: a Node-RED that parsed the body, or has no secret, refuses instead of accepting.
const sample = vectors.cases[0];
const sampleRequest = sample.requests[0];
for (const [secret, payload] of [[sample.secret, JSON.parse(sampleRequest.body)], [undefined, bytes(sampleRequest)], ["", bytes(sampleRequest)]]) {
    const msg = { payload, req: { headers: { "x-signature": sampleRequest.signature } }, res: {} };
    const errors = [];
    const [onward, response] = nodeRedFunction(msg, { get: () => secret }, { error: (text) => errors.push(text) }, crypto, util, Buffer);
    assert.equal(onward, null);
    assert.equal(response.statusCode, 500);
    assert.equal(errors.length, 1);
}

for (const where of skipped) console.log(`skipped: ${where}`);
console.log(`Forwarder check: ${requests} requests of ${vectors.cases.length} cases and ${bodies} malformed bodies answered as the vectors say and handed on as they arrived, by the Node-RED flow and the n8n workflow. Status only: a forwarder stores nothing.`);
