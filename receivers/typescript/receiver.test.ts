// Runs every case of vectors/payloads.json against receiver.ts over real HTTP.
//
//   node --experimental-strip-types --test receiver.test.ts

import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { readFileSync } from "node:fs";
import type { AddressInfo } from "node:net";
import { test } from "node:test";
import { createReceiver, Store } from "./receiver.ts";

type Request = { body: string; signature: string | null };
type Case = { name: string; secret: string; requests: (Request & { expect: { status: number; signature: string } })[]; state: unknown };
type Exchange = { name: string; secret: string; request: Request; expect: { status: number } };

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const cases: Case[] = read("../../vectors/payloads.json").cases;
const exchanges: Exchange[] = read("../../vectors/answers/exchanges.json").cases;

async function withReceiver(secret: string, store: Store, run: (post: (r: Request) => Promise<number>) => Promise<void>) {
  const server = createReceiver(secret, store);
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  const { port } = server.address() as AddressInfo;
  const post = async (request: Request): Promise<number> => {
    const headers: Record<string, string> = { "Content-Type": "application/json; charset=utf-8" };
    if (request.signature !== null) headers["X-Signature"] = request.signature;
    const response = await fetch(`http://127.0.0.1:${port}/`, {
      method: "POST",
      headers,
      body: Buffer.from(request.body, "utf8"), // the bytes on the wire
    });
    await response.arrayBuffer();
    return response.status;
  };
  try {
    await run(post);
  } finally {
    server.closeAllConnections();
    server.close();
  }
}

for (const c of cases) {
  test(c.name, async () => {
    const store = new Store();
    await withReceiver(c.secret, store, async (post) => {
      for (const [index, request] of c.requests.entries()) {
        assert.equal(await post(request), request.expect.status, `request ${index}`);
      }
    });
    assert.deepStrictEqual(store.state(), c.state);
  });

  test(`${c.name}: valid signatures recompute`, () => {
    for (const request of c.requests) {
      if (request.expect.signature !== "valid") continue;
      const digest = createHmac("sha256", c.secret).update(Buffer.from(request.body, "utf8")).digest("hex");
      assert.equal(request.signature, "sha256=" + digest);
    }
  });
}

// The integration's requests get the integration's status here too. The answer body is not
// compared: this receiver does not implement the optional signed answer.
for (const e of exchanges) {
  test(`answers/exchanges: ${e.name}`, async () => {
    await withReceiver(e.secret, new Store(), async (post) => {
      assert.equal(await post(e.request), e.expect.status);
    });
  });
}
