// A minimal Life Dashboard Protocol receiver. Node 22.18 or newer, no dependencies.
//
//   export LIFE_DASHBOARD_SECRET=...   # or --secret, which other users on the machine can see in ps
//   node receiver.ts [--host 0.0.0.0] [--port 8765] [--store store.json]
//
// It verifies X-Signature over the raw body, answers 401 when it does not match, refuses a body of
// another major version with 400, answers a test ping without storing anything, and keeps the rest
// in memory, saved to a JSON file with --store: records by type and uuid, days (daily_totals,
// screen_time, activity_rings) by key and date, and deletions. sequence settles what a late
// payload may change. One phone per receiver: sequence counts per install.

import { createHmac, timingSafeEqual } from "node:crypto";
import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { createServer, type Server, type ServerResponse } from "node:http";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
type JsonObject = { [key: string]: Json };
type Row = { seq: number | null; data: JsonObject };
type Table<T> = Map<string, Map<string, T>>;
export type State = { records: Record<string, Record<string, Json>>; days: Record<string, Record<string, Json>> };

const DAY_KEYS = new Set(["daily_totals", "screen_time", "activity_rings"]);
const DERIVED = new Set(["sleep", "menstruation_period"]); // the iOS app builds these, with a uuid from their first sample
export const MAX_BODY = 32 * 1024 * 1024; // a backfill payload can be several megabytes

export function signatureOk(secret: string, body: Buffer, header: string | undefined): boolean {
  // sha256= and the lowercase hex HMAC-SHA256 of the raw body, keyed with the secret's UTF-8.
  const expected = Buffer.from("sha256=" + createHmac("sha256", secret).update(body).digest("hex"));
  const given = Buffer.from(header ?? "");
  // timingSafeEqual throws on different lengths, so compare those first.
  return given.length === expected.length && timingSafeEqual(given, expected);
}

const isObject = (value: unknown): value is JsonObject =>
  typeof value === "object" && value !== null && !Array.isArray(value);

// Whether a payload with seq may replace what came from stored. Without a sequence on either side
// (a very old app, or stored before a reinstall) nothing is known to be older, so it may.
const newer = (stored: number | null, seq: number | null): boolean => stored === null || seq === null || seq >= stored;

// Seconds since the epoch; Date.parse takes Z, offsets and any fraction.
function instant(value: Json | undefined): number | null {
  const ms = typeof value === "string" ? Date.parse(value) : NaN;
  return Number.isNaN(ms) ? null : ms / 1000;
}

// The time a record the iOS app builds itself covers: a night of sleep, or a period.
function span(type: string, record: JsonObject): [number, number] | null {
  if (type === "sleep") {
    const end = instant(record.session_end_time);
    const length = record.duration_seconds;
    return end !== null && typeof length === "number" ? [end - length, end] : null;
  }
  const start = instant(record.start_time);
  const end = instant(record.end_time);
  return start !== null && end !== null ? [start, end] : null;
}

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
  highest: { seq: number; at: number } | null;
  path: string | undefined;

  constructor(path?: string) {
    this.path = path;
    const saved = path && existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : {};
    this.records = toTable(saved.records);
    this.days = toTable(saved.days);
    this.deleted = toTable(saved.deleted);
    this.highest = saved.highest ?? null;
  }

  apply(payload: JsonObject): void {
    const seq = Number.isInteger(payload.sequence) ? (payload.sequence as number) : null;
    const ios = payload.source === "healthkit_ios";
    const stored = new Set<string>(); // what this payload stored, so its own records never replace each other
    this.newInstall(seq, instant(payload.timestamp));
    // Deletions first, so a record in the same payload that replaces a deleted one stays.
    for (const item of Array.isArray(payload.deleted_records) ? payload.deleted_records : []) {
      if (isObject(item) && typeof item.type === "string" && typeof item.uuid === "string") this.delete(item.type, item.uuid, seq);
    }
    for (const [key, value] of Object.entries(payload)) {
      if (key === "deleted_records" || !Array.isArray(value)) continue;
      for (const item of value) {
        if (!isObject(item)) continue;
        if (DAY_KEYS.has(key) && typeof item.date === "string") this.day(key, item, seq);
        else if (typeof item.uuid === "string" && !("bucket_start" in item)) this.record(key, item, seq, ios, stored);
      }
    }
    if (this.path) {
      const saved = { records: toObject(this.records), days: toObject(this.days), deleted: toObject(this.deleted), highest: this.highest };
      // Write a new file and move it over the old one, so a crash never leaves half a file.
      writeFileSync(this.path + ".tmp", JSON.stringify(saved), { mode: 0o600 }); // health data: owner only
      renameSync(this.path + ".tmp", this.path);
    }
  }

  // sequence starts again at 1 after a reinstall. A payload with a lower sequence than the highest
  // applied but a later timestamp comes from a new install: forget the stored sequence numbers, so
  // its payloads apply. A late payload keeps the timestamp it was built with, so it never looks new.
  private newInstall(seq: number | null, at: number | null): void {
    if (seq === null || at === null) return;
    const reinstalled = this.highest !== null && seq < this.highest.seq && at > this.highest.at;
    if (reinstalled) {
      for (const table of [this.records, this.days]) for (const rows of table.values()) for (const row of rows.values()) row.seq = null;
      for (const rows of this.deleted.values()) for (const id of rows.keys()) rows.set(id, null);
    }
    if (this.highest === null || seq >= this.highest.seq || reinstalled) this.highest = { seq, at };
  }

  // Deleted by a newer payload than this one: it stays deleted. A later payload restores it.
  private deletedLater(type: string, uuid: Json | undefined, seq: number | null): boolean {
    if (typeof uuid !== "string" || seq === null) return false;
    // A sample <record id>#<ms> goes with its record.
    return [uuid, uuid.split("#")[0]].some((id) => {
      const at = this.deleted.get(type)?.get(id);
      return at !== undefined && at !== null && at > seq;
    });
  }

  private delete(type: string, uuid: string, seq: number | null): void {
    const tombstones = inner(this.deleted, type);
    const before = tombstones.get(uuid);
    if (before === undefined || newer(before, seq)) tombstones.set(uuid, seq);
    const records = inner(this.records, type);
    for (const [id, row] of records) {
      if (!newer(row.seq, seq)) continue;
      // A heart rate deletion names the record; its samples are stored as <uuid>#<ms>.
      if (id === uuid || id.startsWith(uuid + "#")) {
        records.delete(id);
      } else if (type === "sleep" && Array.isArray(row.data.stages)) {
        // On iOS a sleep deletion names a stage, and the night is not sent again for it.
        const stages = row.data.stages;
        const kept = stages.filter((s) => !(isObject(s) && s.uuid === uuid));
        if (kept.length === 0 && stages.length > 0) records.delete(id);
        else if (kept.length < stages.length) row.data = { ...row.data, stages: kept };
      }
    }
  }

  private day(key: string, day: JsonObject, seq: number | null): void {
    const rows = inner(this.days, key);
    const stored = rows.get(day.date as string);
    if (stored && !newer(stored.seq, seq)) return;
    // A field left out is unknown, not 0 (iOS leaves one out when its query failed): keep the stored one.
    const data = stored && key === "daily_totals" ? { ...stored.data, ...day } : day;
    rows.set(day.date as string, { seq, data });
  }

  private record(type: string, record: JsonObject, seq: number | null, ios: boolean, fresh: Set<string>): void {
    const uuid = record.uuid as string;
    const rows = inner(this.records, type);
    const stored = rows.get(uuid);
    if (this.deletedLater(type, uuid, seq) || (stored && !newer(stored.seq, seq))) return;
    if (type === "sleep" && Array.isArray(record.stages)) {
      const stages = record.stages.filter((s) => !(isObject(s) && this.deletedLater("sleep", s.uuid, seq)));
      if (stages.length < record.stages.length) record = { ...record, stages };
    }
    if (DERIVED.has(type) && ios) {
      // iOS derives a night's or a period's uuid from its first sample, so the same one can come back
      // under a new uuid. A stored one from the same source that overlaps it is an older copy. Not one
      // from this payload: the app can split a night into two sessions that overlap.
      const older = this.olderCopies(type, rows, record, seq, fresh);
      if (older === null) return;
      for (const id of older) rows.delete(id);
    }
    rows.set(uuid, { seq, data: record });
    fresh.add(`${type}/${uuid}`);
  }

  // The uuids of stored records this one replaces, or null when a newer one already covers its time.
  private olderCopies(type: string, rows: Map<string, Row>, record: JsonObject, seq: number | null, fresh: Set<string>): string[] | null {
    const mine = span(type, record);
    const found: string[] = [];
    for (const [id, row] of rows) {
      const theirs = span(type, row.data);
      if (id === record.uuid || fresh.has(`${type}/${id}`) || !mine || !theirs || row.data.source !== record.source) continue;
      if (mine[0] <= theirs[1] && theirs[0] <= mine[1]) {
        if (!newer(row.seq, seq)) return null;
        found.push(id);
      }
    }
    return found;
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

export function createReceiver(secret: string, store: Store, log = false): Server {
  const server = createServer((req, res) => {
    if (req.method === "GET") return reply(res, 200, { receiver: "life-dashboard-protocol typescript reference" });
    if (req.method !== "POST") return reply(res, 405, { error: "use POST" });
    const done = (status: number, answer: JsonObject, payload?: JsonObject) => {
      reply(res, status, answer);
      // Counts only: the values are health data, and the request line can hold a token.
      if (log) {
        const counts = Object.entries(payload ?? {}).filter(([, v]) => Array.isArray(v)).map(([k, v]) => `${k}=${(v as Json[]).length}`);
        console.log([status, req.headers["content-length"] ?? "-", "bytes", ...counts].join(" "));
      }
    };
    const refuse = (status: number, error: string) => {
      if (res.headersSent) return;
      res.setHeader("Connection", "close"); // and stop reading what the client still sends
      done(status, { error });
      res.on("finish", () => req.destroy());
    };
    const declared = Number(req.headers["content-length"]);
    if (req.headers["content-length"] === undefined) return refuse(411, "Content-Length required"); // the apps always send it
    if (declared > MAX_BODY) return refuse(413, "payload too large");
    const chunks: Buffer[] = [];
    let size = 0;
    req.on("data", (chunk: Buffer) => {
      size += chunk.length;
      if (size > MAX_BODY) return refuse(413, "payload too large");
      chunks.push(chunk);
    });
    req.on("end", () => {
      if (res.headersSent) return;
      const body = Buffer.concat(chunks);
      // Over the bytes as they arrived, before parsing: parsed and written again they differ.
      const header = req.headers["x-signature"];
      if (!signatureOk(secret, body, typeof header === "string" ? header : undefined)) {
        return done(401, { error: "invalid signature" });
      }
      let payload: unknown = null;
      try {
        payload = JSON.parse(body.toString("utf8"));
      } catch {
        // answered below
      }
      if (!isObject(payload)) return done(400, { error: "not a JSON object" });
      const protocol = payload.protocol; // absent means 1.x; another major is not ours to read
      if (protocol !== undefined && !(typeof protocol === "string" && protocol.split(".")[0] === "1")) {
        return done(400, { error: "unsupported protocol version" });
      }
      if (payload.test !== true) store.apply(payload); // a test ping carries no data
      done(200, {}, payload);
    });
  });
  server.headersTimeout = 30_000; // a client that stalls is dropped
  server.requestTimeout = 60_000; // the whole body
  server.maxConnections = 64;
  return server;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { values } = parseArgs({
    options: {
      secret: { type: "string", default: process.env.LIFE_DASHBOARD_SECRET ?? "" },
      host: { type: "string", default: "0.0.0.0" },
      port: { type: "string", default: "8765" },
      store: { type: "string" },
    },
  });
  const secret = values.secret.trim();
  if (secret.length < 16) {
    console.error("The secret must be at least 16 characters: set LIFE_DASHBOARD_SECRET or --secret. Make one with");
    console.error("  node -e 'console.log(require(\"node:crypto\").randomBytes(32).toString(\"base64url\"))'");
    process.exit(2);
  }
  const server = createReceiver(secret, new Store(values.store), true);
  server.listen(Number(values.port), values.host, () => {
    console.log(`Listening on http://${values.host}:${values.port}/` + (values.store ? `, storing in ${values.store}` : ", in memory"));
  });
}
