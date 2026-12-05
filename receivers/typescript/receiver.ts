// A minimal Life Dashboard Protocol receiver. Node 22.18 or newer, no dependencies.
//
//   export LIFE_DASHBOARD_SECRET=...   # or --secret, which other users on the machine can see in ps
//   node receiver.ts [--host 0.0.0.0] [--port 8765] [--store store.json]
//
// It verifies X-Signature over the raw body, answers 401 when it does not match, refuses a body that
// is not JSON or of another major version with 400, answers a test ping without storing anything,
// and keeps the rest in memory, saved to a JSON file with --store: records by type and uuid, days
// (daily_totals, screen_time, activity_rings) by key and date, buckets by type and window, and
// deletions. sequence settles what a late payload may change. One phone per receiver: sequence
// counts per install.

import { createHash, createHmac, timingSafeEqual } from "node:crypto";
import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { createServer, type Server, type ServerResponse } from "node:http";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
type JsonObject = { [key: string]: Json };
// The payload a record, a day or a deletion came from: its sequence, which orders the payloads of
// one install, its timestamp (when it was built), and its top-level source (which sender built it).
type Origin = { seq: number | null; at: number | null; source: string | null };
type Row = { seq: number | null; data: JsonObject; sender?: string | null };
type Tombstone = { seq: number | null; at: number | null };
type Table<T> = Map<string, Map<string, T>>;
type Section = Record<string, Record<string, Json>>;
export type State = { records: Section; days: Section; buckets: Section };

const DAY_KEYS = new Set(["daily_totals", "screen_time", "activity_rings"]);
const DERIVED = new Set(["sleep", "menstruation_period"]); // the iOS app builds these, with a uuid from their first sample
const HRV_METHOD = new Map([["health_connect", "rmssd"], ["healthkit_ios", "sdnn"]]); // what each app measures, when a record does not say
export const MAX_BODY = 32 * 1024 * 1024; // a backfill payload can be several megabytes
// Change these before createReceiver, as the tests do.
export const LIMITS = {
  connections: 64, // open at once; one more is closed right away, and the app tries again
  headMs: 10_000, // the request line and the headers
  bodyMs: 60_000, // the whole request
  readMs: 10_000, // without a byte: the apps give up after 10 seconds without progress too
};

export function signatureOk(secret: string, body: Buffer, header: string | undefined): boolean {
  // sha256= and the lowercase hex HMAC-SHA256 of the raw body, keyed with the secret's UTF-8.
  const expected = Buffer.from("sha256=" + createHmac("sha256", secret).update(body).digest("hex"));
  const given = Buffer.from(header ?? "");
  // timingSafeEqual throws on different lengths, so compare those first.
  return given.length === expected.length && timingSafeEqual(given, expected);
}

const isObject = (value: unknown): value is JsonObject =>
  typeof value === "object" && value !== null && !Array.isArray(value);

// The body as JSON (RFC 8259), or null when it is not. UTF-8 only: fatal makes the decoder refuse
// bytes that Buffer.toString would quietly replace. It skips a BOM in front: a sender must not
// write one, and reading past it loses nothing. JSON.parse already refuses NaN and Infinity.
export function parse(body: Buffer): unknown {
  try {
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(body));
  } catch {
    return null;
  }
}

const isNumber = (value: unknown): value is number => typeof value === "number";

// Two parts of one bucket window as one: counts and totals added, the range widened, the average weighted.
function combine(old: JsonObject, add: JsonObject): JsonObject {
  const [n1, n2] = [old, add].map((b) => (isNumber(b.sample_count) ? b.sample_count : 0));
  const out: JsonObject = { ...old, ...add, sample_count: n1 + n2 };
  delete out.complete; // the stored window was whole; with a part added nobody vouches for the sum
  if (isNumber(old.total) && isNumber(add.total)) out.total = old.total + add.total;
  if (isNumber(old.min) && isNumber(add.min)) out.min = Math.min(old.min, add.min);
  if (isNumber(old.max) && isNumber(add.max)) out.max = Math.max(old.max, add.max);
  if (isNumber(old.avg) && isNumber(add.avg) && n1 + n2) out.avg = (old.avg * n1 + add.avg * n2) / (n1 + n2);
  const sources = [old, add].flatMap((b) => (Array.isArray(b.sources) ? b.sources : [])).filter((s) => typeof s === "string");
  if (sources.length) out.sources = [...new Set(sources)];
  return out;
}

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
  deleted: Table<Tombstone>;
  buckets: Table<JsonObject>;
  applied: Set<string>; // the bodies whose buckets went in
  highest: { seq: number; at: number } | null;
  path: string | undefined;

  constructor(path?: string) {
    this.path = path;
    const saved = path && existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : {};
    this.records = toTable(saved.records);
    this.days = toTable(saved.days);
    this.deleted = toTable(saved.deleted);
    // A file written by an earlier version of this receiver holds the sequence alone.
    for (const rows of this.deleted.values()) for (const [id, t] of rows) if (!isObject(t)) rows.set(id, { seq: t, at: null });
    this.buckets = toTable(saved.buckets);
    this.applied = new Set(saved.applied);
    this.highest = saved.highest ?? null;
  }

  // Stores what a payload carries; body is the bytes it arrived as. A heartbeat needs no case of
  // its own: it carries a writeback block and nothing to store. A payload that has deletions or
  // records next to that block is not one, and is applied like any other.
  apply(payload: JsonObject, body: Buffer): void {
    const origin: Origin = {
      // A whole number that fits a double, read the same way by the Python receiver.
      seq: Number.isSafeInteger(payload.sequence) ? (payload.sequence as number) : null,
      at: instant(payload.timestamp),
      source: typeof payload.source === "string" ? payload.source : null,
    };
    const stored = new Set<string>(); // what this payload stored, so its own records never replace each other
    const buckets: [string, JsonObject][] = [];
    this.newInstall(origin);
    // Deletions first, so a record in the same payload that replaces a deleted one stays.
    for (const item of Array.isArray(payload.deleted_records) ? payload.deleted_records : []) {
      if (isObject(item) && typeof item.type === "string" && typeof item.uuid === "string") this.delete(item.type, item.uuid, origin);
    }
    for (const [key, value] of Object.entries(payload)) {
      if (key === "deleted_records" || !Array.isArray(value)) continue;
      for (const item of value) {
        if (!isObject(item)) continue;
        if (DAY_KEYS.has(key) && typeof item.date === "string") {
          // screen_time is the one source of a Screen Time payload; any other source, known or
          // not, is a health payload, which has no such days.
          if (key !== "screen_time" || origin.source === "screen_time") this.day(key, item, origin);
        } else if (typeof item.bucket_start === "string") buckets.push([key, item]);
        else if (typeof item.uuid === "string") this.record(key, item, origin, stored);
      }
    }
    // Records and days can be applied twice; a bucket that is combined twice counts twice. So
    // remember the bodies whose buckets went in, and leave those of a repeat out.
    const hash = createHash("sha256").update(body).digest("hex");
    if (buckets.length > 0 && !this.applied.has(hash)) {
      this.applied.add(hash);
      for (const [key, item] of buckets) this.bucket(key, item);
    }
    if (this.path) {
      const saved = {
        records: toObject(this.records), days: toObject(this.days), deleted: toObject(this.deleted),
        buckets: toObject(this.buckets), applied: [...this.applied], highest: this.highest,
      };
      // Write a new file and move it over the old one, so a crash never leaves half a file.
      writeFileSync(this.path + ".tmp", JSON.stringify(saved), { mode: 0o600 }); // health data: owner only
      renameSync(this.path + ".tmp", this.path);
    }
  }

  // sequence starts again at 1 after a reinstall. A payload with a lower sequence than the highest
  // applied but a later timestamp comes from a new install: forget the stored sequence numbers, so
  // its payloads apply. A late payload keeps the timestamp it was built with, so it never looks new.
  // A deletion keeps its timestamp, which still says which payloads are older than it.
  private newInstall({ seq, at }: Origin): void {
    if (seq === null || at === null) return;
    const reinstalled = this.highest !== null && seq < this.highest.seq && at > this.highest.at;
    if (reinstalled) {
      for (const table of [this.records, this.days, this.deleted]) for (const rows of table.values()) for (const row of rows.values()) row.seq = null;
    }
    if (this.highest === null || seq >= this.highest.seq || reinstalled) this.highest = { seq, at };
  }

  // Deleted by a newer payload than this one: it stays deleted. Newer by sequence, or built later:
  // the sequence of another install says nothing here, and a replayed payload of an old install
  // must not bring a record back. A payload built after the deletion restores it.
  private deletedLater(type: string, uuid: Json | undefined, { seq, at }: Origin): boolean {
    if (typeof uuid !== "string") return false;
    // A sample <record id>#<ms> goes with its record.
    return [uuid, uuid.split("#")[0]].some((id) => {
      const gone = this.deleted.get(type)?.get(id);
      if (!gone) return false;
      return (gone.seq !== null && seq !== null && gone.seq > seq) || (gone.at !== null && at !== null && gone.at > at);
    });
  }

  private delete(type: string, uuid: string, origin: Origin): void {
    const seq = origin.seq;
    // An older deletion does not weaken a newer one. The tombstone keeps the timestamp next to the
    // sequence: it is what still orders it after a reinstall.
    if (!this.deletedLater(type, uuid, origin)) inner(this.deleted, type).set(uuid, { seq, at: origin.at });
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

  private day(key: string, day: JsonObject, { seq, source }: Origin): void {
    const rows = inner(this.days, key);
    const stored = rows.get(day.date as string);
    if (stored && !newer(stored.seq, seq)) return;
    const held = stored?.data ?? {};
    if (key === "daily_totals") {
      // A field left out is unknown, not 0 (iOS leaves one out when its query failed): keep the stored one.
      day = { ...held, ...day };
    } else if (key === "screen_time" && !("slots" in day)) {
      // A day without slots is one this payload does not cover: keep the stored quarters.
      for (const k of ["slot_minutes", "slots"]) if (k in held) day = { ...day, [k]: held[k] };
    }
    rows.set(day.date as string, { seq, data: day, sender: source });
  }

  // A window that comes again replaces the stored one when it says complete, and adds to it otherwise.
  private bucket(type: string, bucket: JsonObject): void {
    const rows = inner(this.buckets, type);
    const stored = rows.get(bucket.bucket_start as string);
    rows.set(bucket.bucket_start as string, stored && bucket.complete !== true ? combine(stored, bucket) : bucket);
  }

  private record(type: string, record: JsonObject, origin: Origin, fresh: Set<string>): void {
    const uuid = record.uuid as string;
    const seq = origin.seq;
    const rows = inner(this.records, type);
    const stored = rows.get(uuid);
    if (this.deletedLater(type, uuid, origin) || (stored && !newer(stored.seq, seq))) return;
    if (type === "exercise" && stored) {
      // Left out is unknown, not gone: Android sends a session without them when it ran out of time.
      for (const k of ["kcal", "meters"]) if (k in stored.data && !(k in record)) record = { ...record, [k]: stored.data[k] };
    }
    if (type === "sleep" && Array.isArray(record.stages)) {
      const stages = record.stages.filter((s) => !(isObject(s) && this.deletedLater("sleep", s.uuid, origin)));
      if (stages.length < record.stages.length) record = { ...record, stages };
    }
    if (DERIVED.has(type) && origin.source === "healthkit_ios") {
      // iOS derives a night's or a period's uuid from its first sample, so the same one can come back
      // under a new uuid. A stored one from the same source that overlaps it is an older copy. Not one
      // from this payload: the app can split a night into two sessions that overlap.
      const older = this.olderCopies(type, rows, record, seq, fresh);
      if (older === null) return;
      for (const id of older) rows.delete(id);
    }
    rows.set(uuid, { seq, data: record, sender: origin.source });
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
    return { records: view(this.records), days: view(this.days), buckets: toObject(this.buckets) };
  }

  // Heart rate variability as one series per method, never mixed: Android's figure is RMSSD and the
  // iPhone's SDNN. A record says which in method; one that does not is read by the source of its
  // payload, and under "unknown" when that is another sender's.
  hrv(): Record<string, JsonObject[]> {
    const out: Record<string, JsonObject[]> = {};
    for (const row of this.records.get("heart_rate_variability")?.values() ?? []) {
      const method = typeof row.data.method === "string" ? row.data.method : HRV_METHOD.get(row.sender ?? "") ?? "unknown";
      (out[method] ??= []).push(row.data);
    }
    return out;
  }
}

function reply(res: ServerResponse, status: number, answer: JsonObject): void {
  // No X-Signature on the answer: a wrong one would fail the app's check after pairing.
  res.writeHead(status, { "Content-Type": "application/json" }).end(JSON.stringify(answer));
}

export function createReceiver(secret: string, store: Store, log = false): Server {
  // Node checks its own two deadlines only this often; the default is every 30 seconds.
  const server = createServer({ connectionsCheckingInterval: 1000 }, (req, res) => {
    if (req.method === "GET") return reply(res, 200, { receiver: "life-dashboard-protocol typescript reference" });
    if (req.method !== "POST") return reply(res, 405, { error: "use POST" });
    const done = (status: number, answer: JsonObject, payload?: JsonObject) => {
      reply(res, status, answer);
      // Counts only: the values are health data, and the request line can hold a token.
      if (log) {
        const counts = Object.entries(payload ?? {}).filter(([, v]) => Array.isArray(v)).map(([k, v]) => `${k}=${(v as Json[]).length}`);
        const source = payload?.source; // which sender, known or not
        const label = typeof source === "string" && /^[a-z][a-z0-9_.-]{1,63}$/.test(source) ? source : "-";
        console.log([status, req.headers["content-length"] ?? "-", "bytes", label, ...counts].join(" "));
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
      const payload = parse(body);
      if (!isObject(payload)) return done(400, { error: "not a JSON object" });
      const protocol = payload.protocol; // absent or null means 1.x; another major is not ours to read
      if (protocol !== undefined && protocol !== null && !(typeof protocol === "string" && protocol.split(".")[0] === "1")) {
        return done(400, { error: "unsupported protocol version" });
      }
      if (payload.test !== true) store.apply(payload, body); // a test ping carries no data
      done(200, {}, payload);
    });
  });
  // Node handles every connection on one thread, so a slow client blocks nobody; these keep slow
  // clients from filling the table of connections instead.
  server.maxConnections = LIMITS.connections;
  server.headersTimeout = LIMITS.headMs;
  server.requestTimeout = LIMITS.bodyMs;
  server.timeout = LIMITS.readMs; // a socket that is silent this long is closed
  return server;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const { values } = parseArgs({
    options: {
      secret: { type: "string", default: process.env.LIFE_DASHBOARD_SECRET ?? "" },
      host: { type: "string", default: "0.0.0.0" },
      port: { type: "string", default: "8765" },
      store: { type: "string" },
      state: { type: "boolean", default: false },
    },
  });
  if (values.state) {
    // What the store holds as JSON, in the shape of a vector's state: for vectors/check_receiver.py --state-command.
    const store = new Store(values.store);
    const methods = Object.entries(store.hrv()).flatMap(([method, series]) => series.map((record) => [record.uuid, method]));
    console.log(JSON.stringify({ ...store.state(), hrv: Object.fromEntries(methods) }));
    process.exit(0);
  }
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
