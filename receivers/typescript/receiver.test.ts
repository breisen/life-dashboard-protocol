// Runs every case of vectors/payloads.json against receiver.ts over real HTTP.
//
//   node --test receiver.test.ts

import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { createHmac } from "node:crypto";
import { mkdtempSync, readFileSync, rmSync, statSync, writeFileSync } from "node:fs";
import { connect, type AddressInfo, type Socket } from "node:net";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { setTimeout as sleep } from "node:timers/promises";
import { fileURLToPath } from "node:url";
import { createReceiver, LIMITS, MAX_BODY, Store } from "./receiver.ts";

type Request = { body?: string; body_base64?: string; signature: string | null };
type Case = {
  name: string; secret: string; requests: (Request & { expect: { status: number; signature: string } })[];
  state: unknown; hrv?: Record<string, string>;
};
type Exchange = { name: string; secret: string; request: Request; expect: { status: number } };

const read = (path: string) => JSON.parse(readFileSync(new URL(path, import.meta.url), "utf8"));
const cases: Case[] = read("../../vectors/payloads.json").cases;
const exchanges: Exchange[] = read("../../vectors/answers/exchanges.json").cases;

type Post = (r: Request) => Promise<number>;

// The bytes on the wire: the body's UTF-8, or body_base64 decoded when the bytes are not UTF-8.
const wire = (r: Request) => (r.body !== undefined ? Buffer.from(r.body, "utf8") : Buffer.from(r.body_base64!, "base64"));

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
      body: wire(request),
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
    if (c.hrv) {
      // The method each heart rate variability record is read with, which the state does not show.
      const read = Object.entries(store.hrv()).flatMap(([method, series]) => series.map((record) => [record.uuid, method]));
      assert.deepStrictEqual(Object.fromEntries(read), c.hrv);
    }
  });

  test(`${c.name}: valid signatures recompute`, () => {
    for (const request of c.requests) {
      if (request.expect.signature !== "valid") continue;
      const digest = createHmac("sha256", c.secret).update(wire(request)).digest("hex");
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

const SECRET = "q7Vx2LmN9pRt4KwZ8sYb3HcJ6fGd1EaU0oTiXnQyWvM";
const named = (name: string) => cases.find((x) => x.name === name)!;

test("rows are labelled with the sender, also one this receiver does not know", async () => {
  const store = new Store();
  await withReceiver(SECRET, store, async (post) => {
    for (const name of ["another-sender", "android-screen-time"]) assert.equal(await post(named(name).requests[0]), 200);
  });
  const senders = (table: typeof store.records) => [...table].map(([key, rows]) => [key, [...new Set([...rows.values()].map((r) => r.sender))]]);
  assert.deepStrictEqual(senders(store.records), [["steps", ["com.example.healthapp"]], ["heart_rate_variability", ["com.example.healthapp"]]]);
  assert.deepStrictEqual(senders(store.days), [["daily_totals", ["com.example.healthapp"]], ["screen_time", ["screen_time"]]]);
});

test("screen_time days only from a Screen Time payload", () => {
  const store = new Store();
  const day = { date: "2026-11-20", total_screen_time_minutes: 6 };
  store.apply({ timestamp: "2026-11-20T07:15:04Z", source: "com.example.healthapp", screen_time: [day] }, Buffer.from("1"));
  assert.deepStrictEqual(store.state().days, {});
  store.apply({ timestamp: "2026-11-20T07:15:04Z", source: "screen_time", screen_time: [day] }, Buffer.from("2"));
  assert.deepStrictEqual(store.state().days, { screen_time: { "2026-11-20": day } });
});

test("a store file reads back, also one of an earlier version, and --state prints it", () => {
  const dir = mkdtempSync(join(tmpdir(), "ldp-"));
  try {
    const path = join(dir, "store.json");
    // As the receiver wrote it before tombstones kept a timestamp: the sequence alone.
    writeFileSync(path, JSON.stringify({ records: {}, days: {}, deleted: { steps: { gone: 5 } }, highest: null }));
    const c = named("buckets-combined-and-replaced");
    const store = new Store(path);
    for (const request of c.requests) store.apply(JSON.parse(request.body!), wire(request));
    assert.deepStrictEqual(new Store(path).state(), c.state);
    assert.deepStrictEqual(new Store(path).deleted.get("steps")?.get("gone"), { seq: 5, at: null });
    const printed = execFileSync(process.execPath, [fileURLToPath(new URL("receiver.ts", import.meta.url)), "--store", path, "--state"]);
    assert.deepStrictEqual(JSON.parse(printed.toString("utf8")), { ...(c.state as object), hrv: {} });
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
});

// Connections that send half a request head and then nothing.
async function slowClients(port: number, count: number): Promise<Socket[]> {
  const clients = Array.from({ length: count }, () => connect(port, "127.0.0.1"));
  for (const client of clients) {
    client.on("error", () => {});
    client.write("POST / HTTP/1.1\r\nHost: localhost\r\nContent-Length: 10");
  }
  await sleep(200);
  return clients;
}

const closed = (client: Socket) => new Promise<void>((resolve) => (client.destroyed ? resolve() : client.once("close", () => resolve())));

async function withLimits(limits: Partial<typeof LIMITS>, run: () => Promise<void>) {
  const before = { ...LIMITS };
  Object.assign(LIMITS, limits);
  try {
    await run();
  } finally {
    Object.assign(LIMITS, before);
  }
}

test("slow connections do not keep others out", async () => {
  await withReceiver(SECRET, new Store(), async (post, port) => {
    const clients = await slowClients(port, 16);
    const started = Date.now();
    assert.equal(await post(named("android-test-ping").requests[0]), 200);
    assert.ok(Date.now() - started < 2000);
    for (const client of clients) client.destroy();
  });
});

test("a slow connection is dropped: a head or a body that takes too long, and a silent one", async () => {
  // Node looks at the two deadlines once a second.
  await withLimits({ headMs: 500, bodyMs: 1000, readMs: 60_000 }, async () => {
    await withReceiver(SECRET, new Store(), async (_post, port) => {
      const [head] = await slowClients(port, 1);
      const body = connect(port, "127.0.0.1", () => body.write("POST / HTTP/1.1\r\nHost: localhost\r\nContent-Length: 10\r\n\r\n{"));
      body.on("error", () => {});
      const started = Date.now();
      // A byte every 0.1 s keeps a timeout on silence from ever firing.
      const trickle = setInterval(() => [head, body].forEach((client) => client.destroyed || client.write(" ")), 100);
      await Promise.all([closed(head), closed(body)]);
      clearInterval(trickle);
      assert.ok(Date.now() - started < 4000);
    });
  });
  await withLimits({ readMs: 300 }, async () => {
    await withReceiver(SECRET, new Store(), async (_post, port) => {
      const [silent] = await slowClients(port, 1);
      const started = Date.now();
      await closed(silent);
      assert.ok(Date.now() - started < 2000);
    });
  });
});

test("full: one more is turned away at once, and a place that comes free is used again", async () => {
  await withLimits({ connections: 4 }, async () => {
    await withReceiver(SECRET, new Store(), async (post, port) => {
      const clients = await slowClients(port, 4);
      const started = Date.now();
      await assert.rejects(post(named("android-test-ping").requests[0])); // closed: the app tries again
      assert.ok(Date.now() - started < 2000);
      for (const client of clients) client.destroy();
      await sleep(200);
      assert.equal(await post(named("android-test-ping").requests[0]), 200);
    });
  });
});
