// Runs every case of vectors/payloads.json against receiver.ts over real HTTP.
//
//   node --test receiver.test.ts

import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync, statSync } from "node:fs";
import { connect, type AddressInfo } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { createReceiver, MAX_BODY, Store } from "./receiver.ts";

type Request = { body: string; signature: string | null };
type Case = { name: string; secret: string; requests: (Request & { expect: { status: number; signature: string } })[]; state: unknown };
type Exchange = { name: string; secret: string; request: Request; expect: { status: number } };

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const cases: Case[] = read("../../vectors/payloads.json").cases;
const exchanges: Exchange[] = read("../../vectors/answers/exchanges.json").cases;

type Post = (r: Request) => Promise<number>;

async function withReceiver(secret: string, store: Store, run: (post: Post, port: number) => Promise<void>) {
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
    await run(post, port);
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

// A request head as given and no body, as a client that lies about its body sends it; the status it gets.
function rawStatus(port: number, head: string): Promise<number> {
  return new Promise((resolve, reject) => {
    const socket = connect(port, "127.0.0.1", () => socket.write(head + "\r\n"));
    let answer = "";
    socket.on("data", (chunk) => {
      answer += chunk.toString("latin1");
      if (answer.includes("\r\n")) {
        resolve(Number(answer.split(" ")[1]));
        socket.destroy();
      }
    });
    socket.on("error", reject);
  });
}

const head = (method: string, ...headers: string[]) => [`${method} / HTTP/1.1`, "Host: localhost", ...headers, ""].join("\r\n");

test("refused before reading: too large, no length, PUT", async () => {
  await withReceiver("q7Vx2LmN9pRt4KwZ8sYb3HcJ6fGd1EaU0oTiXnQyWvM", new Store(), async (_post, port) => {
    assert.equal(await rawStatus(port, head("POST", `Content-Length: ${MAX_BODY + 1}`)), 413);
    assert.equal(await rawStatus(port, head("POST")), 411);
    assert.equal(await rawStatus(port, head("PUT", "Content-Length: 0")), 405);
  });
});

test("the JSON store reads back what it wrote, private to its owner", async () => {
  const dir = mkdtempSync(join(tmpdir(), "ldp-"));
  try {
    const path = join(dir, "store.json");
    const c = cases.find((x) => x.name === "reinstall")!;
    const store = new Store(path);
    await withReceiver(c.secret, store, async (post) => {
      for (const request of c.requests) await post(request);
    });
    assert.deepStrictEqual(new Store(path).state(), c.state);
    if (process.platform !== "win32") assert.equal(statSync(path).mode & 0o077, 0);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});
