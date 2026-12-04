// A minimal Life Dashboard Protocol receiver. Node 22.6 or newer, no dependencies.
//
//   node --experimental-strip-types receiver.ts --secret YOUR_SECRET [--host 0.0.0.0] [--port 8765] [--store store.json]
//
// It verifies X-Signature over the raw body, answers 401 when it does not match, answers a test
// ping without storing anything, and keeps the rest in memory, saved to a JSON file with --store:
// records by type and uuid, days (daily_totals, screen_time, activity_rings) by key and date, and
// deletions. sequence settles what a late payload may change. One phone per receiver: sequence
// counts per install.

import { createHmac, timingSafeEqual } from "node:crypto";
import { existsSync, readFileSync, writeFileSync } from "node:fs";
import { createServer, type Server, type ServerResponse } from "node:http";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
type JsonObject = { [key: string]: Json };
type Row = { seq: number | null; data: Json };
type Table<T> = Map<string, Map<string, T>>;
export type State = { records: Record<string, Record<string, Json>>; days: Record<string, Record<string, Json>> };

const DAY_KEYS = new Set(["daily_totals", "screen_time", "activity_rings"]);
const MAX_BODY = 32 * 1024 * 1024; // a backfill payload can be several megabytes

export function signatureOk(secret: string, body: Buffer, header: string | undefined): boolean {
  // sha256= and the lowercase hex HMAC-SHA256 of the raw body, keyed with the secret's UTF-8.
  const expected = Buffer.from("sha256=" + createHmac("sha256", secret).update(body).digest("hex"));
  const given = Buffer.from(header ?? "");
  // timingSafeEqual throws on different lengths, so compare those first.
  return given.length === expected.length && timingSafeEqual(given, expected);
}

const isObject = (value: unknown): value is JsonObject =>
  typeof value === "object" && value !== null && !Array.isArray(value);

// A stored row gives way unless it came from a payload with a higher sequence. A payload
// without one (a very old iOS app) is not known to be older, so it counts as newer.
const newer = (stored: number | null, seq: number | null): boolean => stored === null || seq === null || seq >= stored;

function inner<T>(table: Table<T>, key: string): Map<string, T> {
  let map = table.get(key);
  if (!map) table.set(key, (map = new Map()));
  return map;
}

const toObject = <T>(table: Table<T>) => Object.fromEntries([...table].map(([k, m]) => [k, Object.fromEntries(m)]));
const toTable = <T>(object: Record<string, Record<string, T>> = {}): Table<T> =>
  new Map(Object.entries(object).map(([k, o]) => [k, new Map(Object.entries(o))]));

export class Store {
  records: Table<Row>;
  days: Table<Row>;
  deleted: Table<number | null>;
  path: string | undefined;

  constructor(path?: string) {
    this.path = path;
    const saved = path && existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : {};
    this.records = toTable(saved.records);
    this.days = toTable(saved.days);
    this.deleted = toTable(saved.deleted);
  }

  apply(payload: JsonObject): void {
    const seq = Number.isInteger(payload.sequence) ? (payload.sequence as number) : null;
    // Deletions first. A heart rate deletion names the record; its samples are <uuid>#<ms>.
    for (const item of Array.isArray(payload.deleted_records) ? payload.deleted_records : []) {
      if (!isObject(item) || typeof item.type !== "string" || typeof item.uuid !== "string") continue;
      const { type, uuid } = item;
      const tombstones = inner(this.deleted, type);
      const before = tombstones.get(uuid);
      if (before === undefined || newer(before, seq)) tombstones.set(uuid, seq);
      const records = inner(this.records, type);
      for (const [id, row] of records) {
        if ((id === uuid || id.startsWith(uuid + "#")) && newer(row.seq, seq)) records.delete(id);
      }
    }
    for (const [key, value] of Object.entries(payload)) {
      if (key === "deleted_records" || !Array.isArray(value)) continue;
      for (const item of value) {
        if (!isObject(item)) continue;
        if (DAY_KEYS.has(key) && typeof item.date === "string") this.put(this.days, key, item.date, seq, item);
        else if (typeof item.uuid === "string" && !("bucket_start" in item) && !this.deletedLater(key, item.uuid, seq)) {
          this.put(this.records, key, item.uuid, seq, item);
        }
      }
    }
    if (this.path) {
      const saved = { records: toObject(this.records), days: toObject(this.days), deleted: toObject(this.deleted) };
      writeFileSync(this.path, JSON.stringify(saved));
    }
  }

  // Deleted by a newer payload than this one: it stays deleted. A later payload restores it.
  private deletedLater(type: string, uuid: string, seq: number | null): boolean {
    const tombstones = this.deleted.get(type);
    return [uuid, uuid.split("#")[0]].some((id) => {
      const at = tombstones?.get(id);
      return seq !== null && at !== undefined && at !== null && at > seq;
    });
  }

  private put(table: Table<Row>, key: string, id: string, seq: number | null, data: Json): void {
    const rows = inner(table, key);
    const stored = rows.get(id);
    if (!stored || newer(stored.seq, seq)) rows.set(id, { seq, data });
  }

  // What is stored, in the shape of a case's state in vectors/payloads.json.
  state(): State {
    const view = (table: Table<Row>) =>
      Object.fromEntries([...table].filter(([, m]) => m.size > 0)
        .map(([k, m]) => [k, Object.fromEntries([...m].map(([id, row]) => [id, row.data]))]));
    return { records: view(this.records), days: view(this.days) };
  }
}

function reply(res: ServerResponse, status: number, answer: JsonObject): void {
  // No X-Signature on the answer: a wrong one would fail the app's check after pairing.
  res.writeHead(status, { "Content-Type": "application/json" }).end(JSON.stringify(answer));
}

export function createReceiver(secret: string, store: Store): Server {
  return createServer((req, res) => {
    if (req.method !== "POST") return reply(res, 200, { ok: true, receiver: "life-dashboard-protocol typescript reference" });
    const chunks: Buffer[] = [];
    let size = 0;
    req.on("data", (chunk: Buffer) => {
      size += chunk.length;
      if (size <= MAX_BODY) chunks.push(chunk);
    });
    req.on("end", () => {
      if (size > MAX_BODY) return reply(res, 413, { error: "payload too large" });
      const body = Buffer.concat(chunks);
      // Over the bytes as they arrived, before parsing: parsed and written again they differ.
      const header = req.headers["x-signature"];
      if (!signatureOk(secret, body, typeof header === "string" ? header : undefined)) {
        return reply(res, 401, { error: "invalid signature" });
      }
      let payload: unknown = null;
      try {
        payload = JSON.parse(body.toString("utf8"));
      } catch {
        // answered below
      }
      if (!isObject(payload)) return reply(res, 400, { error: "not a JSON object" });
      if (payload.test === true) return reply(res, 200, { ok: true, test: true }); // carries no data
      store.apply(payload);
      reply(res, 200, { ok: true });
    });
  });
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { values } = parseArgs({
    options: {
      secret: { type: "string" },
      host: { type: "string", default: "0.0.0.0" },
      port: { type: "string", default: "8765" },
      store: { type: "string" },
    },
  });
  if (!values.secret) {
    console.error("--secret is required: the signing secret, as set in the app or the pairing code");
    process.exit(2);
  }
  const server = createReceiver(values.secret.trim(), new Store(values.store));
  server.listen(Number(values.port), values.host, () => {
    console.log(`Listening on http://${values.host}:${values.port}/` + (values.store ? `, storing in ${values.store}` : ", in memory"));
  });
}
