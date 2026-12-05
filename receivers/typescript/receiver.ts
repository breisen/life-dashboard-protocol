// A minimal Life Dashboard Protocol receiver. Node 22.18 or newer, no dependencies.
//
//   export LIFE_DASHBOARD_SECRET=...   # or --secret, which other users on the machine can see in ps
//   node receiver.ts [--host 0.0.0.0] [--port 8765] [--store store.json]
//
// It verifies X-Signature over the raw body, answers 401 when it does not match, refuses a body that
// is not JSON or of another major version with 400, answers a test ping without storing anything,
// and keeps the rest in memory, saved to a JSON file with --store: records by type and uuid, days
// (daily_totals, screen_time, activity_rings) by key and date, buckets by type and window, and
// deletions. sequence settles what a late payload may change within one install, the payload's
// timestamp across installs. One phone per receiver: sequence counts per install. Every body gets
// an answer, whatever is in it.

import { createHash, createHmac, timingSafeEqual } from "node:crypto";
import { existsSync, readFileSync, renameSync, writeFileSync } from "node:fs";
import { createServer, type Server, type ServerResponse } from "node:http";
import { pathToFileURL } from "node:url";
import { parseArgs } from "node:util";

type Json = null | boolean | number | string | Json[] | { [key: string]: Json };
type JsonObject = { [key: string]: Json };
// The payload a record, a day or a deletion came from: its sequence, which orders the payloads of
// one install, its timestamp (when it was built, in nanoseconds), and its top-level source (which
// sender built it). earlier marks a payload of an earlier install: it has no sequence any more,
// and its timestamp orders it (R38).
type Origin = { seq: number | null; at: bigint | null; source: string | null; earlier?: boolean };
type Row = { seq: number | null; at?: bigint | null; data: JsonObject; sender?: string | null };
type Tombstone = { seq: number | null; at: bigint | null };
type Bucket = { data: JsonObject; sender: string | null };
type Table<T> = Map<string, Map<string, T>>;
type Section = Record<string, Record<string, Json>>;
export type State = { records: Section; days: Section; buckets: Section };

const DAY_KEYS = new Set(["daily_totals", "screen_time", "activity_rings"]);
const DERIVED = new Set(["sleep", "menstruation_period"]); // the iOS app builds these, with a uuid from their first sample
const HRV_METHOD = new Map([["health_connect", "rmssd"], ["healthkit_ios", "sdnn"]]); // what each app measures, when a record does not say
export const MAX_BODY = 32 * 1024 * 1024; // a backfill payload can be several megabytes
export const MAX_DEPTH = 64; // arrays and objects inside each other, the body's own object counted (R39)
const KEY = /^[a-z_][a-z0-9_]{0,63}$/; // a payload key that goes into the log as it is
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

// How many arrays and objects lie inside each other in a JSON text, counted on the bytes before
// anything is built from them: JSON.parse takes a million levels, and JSON.stringify then fails
// on what it made. A bracket inside a string does not count.
function depth(body: Buffer): number {
  let level = 0;
  let deepest = 0;
  let inString = false;
  for (let i = 0; i < body.length; i++) {
    const byte = body[i];
    if (inString) {
      if (byte === 0x5c) i++; // a backslash: skip what it escapes
      else if (byte === 0x22) inString = false;
    } else if (byte === 0x22) inString = true;
    else if (byte === 0x5b || byte === 0x7b) deepest = Math.max(deepest, ++level);
    else if (byte === 0x5d || byte === 0x7d) level--;
  }
  return deepest;
}

const HALF_PAIR = /\p{Surrogate}/u; // with the u flag a pair is one character, so this finds a surrogate without its other half

// What JSON.parse takes and JSON does not have, for every name and value: a number too large for
// a double (1e400), which it reads as Infinity, and half a surrogate pair in a string ("\ud800"),
// which is not text that can be stored.
function strict(name: string, value: unknown): unknown {
  if (value === Infinity || value === -Infinity) throw new SyntaxError("a number that fits no double");
  if (HALF_PAIR.test(name) || (typeof value === "string" && HALF_PAIR.test(value))) throw new SyntaxError("half a surrogate pair");
  return value;
}

// The body as JSON (RFC 8259), or null when it is not, so that every receiver reads the same bytes
// the same way (R29, R39). UTF-8 only: fatal makes the decoder refuse bytes that Buffer.toString
// would quietly replace. It skips a BOM in front: a sender must not write one, and reading past it
// loses nothing. JSON.parse already refuses NaN and Infinity. Nesting stops at MAX_DEPTH.
export function parse(body: Buffer): unknown {
  if (depth(body) > MAX_DEPTH) return null;
  try {
    return JSON.parse(new TextDecoder("utf-8", { fatal: true }).decode(body), strict);
  } catch {
    return null;
  }
}

const isNumber = (value: unknown): value is number => typeof value === "number";

// sequence is a whole number from 0 to 2^53 - 1. Anything else is read as no sequence (R31).
const sequence = (value: unknown): number | null => (Number.isSafeInteger(value) && (value as number) >= 0 ? (value as number) : null);

// Two parts of one bucket window as one: counts and totals added, the range widened, the average weighted.
function combine(old: JsonObject, add: JsonObject): JsonObject {
  const [n1, n2] = [old, add].map((b) => (isNumber(b.sample_count) ? b.sample_count : 0));
  const out: JsonObject = { ...old, ...add, sample_count: n1 + n2 };
  delete out.complete; // the stored window was whole; with a part added nobody vouches for the sum
  if (isNumber(old.total) && isNumber(add.total)) out.total = old.total + add.total;
  if (isNumber(old.min) && isNumber(add.min)) out.min = Math.min(old.min, add.min);
  if (isNumber(old.max) && isNumber(add.max)) out.max = Math.max(old.max, add.max);
  if (isNumber(old.avg) && isNumber(add.avg) && n1 + n2) out.avg = (old.avg * n1 + add.avg * n2) / (n1 + n2);
  // A sum of two huge figures can pass what a double holds: a figure without a finite value is left out.
  for (const key of ["sample_count", "total", "avg"]) if (key in out && !Number.isFinite(out[key])) delete out[key];
  const sources = [old, add].flatMap((b) => (Array.isArray(b.sources) ? b.sources : [])).filter((s) => typeof s === "string");
  if (sources.length) out.sources = [...new Set(sources)];
  return out;
}

// Whether what a payload carries may replace what is stored. Against a payload of an earlier
// install the stored one stays only when it came from a payload built later (R38). Otherwise
// sequence decides, and without one on either side nothing is known to be older (R31).
function newer(stored: { seq: number | null; at?: bigint | null }, origin: Origin): boolean {
  if (origin.earlier) return stored.at == null || origin.at === null || origin.at >= stored.at;
  return stored.seq === null || origin.seq === null || origin.seq >= stored.seq;
}

// The one form of a time in the protocol: RFC 3339 with an upper case T, Z or an offset, and a
// fraction of 0 to 9 digits. The Python receiver has the same pattern and the same arithmetic.
// Date.parse takes more, and differs between engines on what it takes.
const TIME = /^([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})(?:\.([0-9]{1,9}))?(?:Z|([+-])([0-9]{2}):([0-9]{2}))$/;
const MONTH_DAYS = [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];

// Nanoseconds since the epoch for a time in that form, a whole number, so that two times compare
// to the last digit (R40): a Date stops at milliseconds, and a double of seconds a little further.
// null for anything else: a time this receiver cannot read is one it does not have. No lower case
// t or z, no space for the T, no missing zone or offset without a colon, no hour 24, no second 60
// and no year 0000.
export function instant(value: unknown): bigint | null {
  const match = typeof value === "string" ? TIME.exec(value) : null;
  if (!match) return null;
  const [year, month, day, hour, minute, second, offsetHours, offsetMinutes] = [1, 2, 3, 4, 5, 6, 9, 10].map((group) => Number(match[group] ?? 0));
  const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0);
  if (year < 1 || month < 1 || month > 12 || day < 1 || day > MONTH_DAYS[month - 1] + (leap && month === 2 ? 1 : 0)) return null;
  if (hour > 23 || minute > 59 || second > 59 || offsetHours > 23 || offsetMinutes > 59) return null;
  // The days from 1970-01-01 to this date. A year counted from March has its leap day last, and
  // every five months from March hold 153 days.
  const years = year - (month < 3 ? 1 : 0);
  const days = years * 365 + Math.floor(years / 4) - Math.floor(years / 100) + Math.floor(years / 400)
    + Math.floor((153 * ((month + 9) % 12) + 2) / 5) + day - 719469;
  const offset = (offsetHours * 3600 + offsetMinutes * 60) * (match[8] === "-" ? -1 : 1);
  const seconds = days * 86400 + hour * 3600 + minute * 60 + second - offset;
  return BigInt(seconds) * 1_000_000_000n + BigInt((match[7] ?? "").padEnd(9, "0"));
}

// A timestamp as the store file holds it: nanoseconds as text, since JSON has no number that large.
// A file of version 1.2 holds seconds as a number, which is exact to the microsecond, and the
// apps write no more than that.
const stamp = (saved: unknown): bigint | null =>
  typeof saved === "string" ? BigInt(saved) : typeof saved === "number" ? BigInt(Math.round(saved * 1e6)) * 1000n : null;

// The time a record the iOS app builds itself covers, in seconds: a night of sleep, or a period.
function span(type: string, record: JsonObject): [number, number] | null {
  if (type === "sleep") {
    const end = instant(record.session_end_time);
    const length = record.duration_seconds;
    return end !== null && typeof length === "number" ? [Number(end) / 1e9 - length, Number(end) / 1e9] : null;
  }
  const start = instant(record.start_time);
  const end = instant(record.end_time);
  return start !== null && end !== null ? [Number(start) / 1e9, Number(end) / 1e9] : null;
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
  buckets: Table<Bucket>;
  applied: Set<string>; // the bodies whose buckets went in
  // The highest sequence of the current install, the timestamp of that payload, and began, the
  // timestamp of the payload that showed the install was a new one.
  highest: { seq: number; at: bigint | null; began: bigint | null } | null;
  path: string | undefined;

  constructor(path?: string) {
    this.path = path;
    const saved = path && existsSync(path) ? JSON.parse(readFileSync(path, "utf8")) : {};
    this.records = toTable(saved.records);
    this.days = toTable(saved.days);
    this.deleted = toTable(saved.deleted);
    // A file written by an earlier version of this receiver holds the sequence alone.
    for (const rows of this.deleted.values()) for (const [id, t] of rows) if (typeof t !== "object" || t === null) rows.set(id, { seq: t, at: null });
    this.buckets = toTable(saved.buckets);
    // And a bucket without the source of its payload.
    for (const rows of this.buckets.values()) for (const [start, b] of rows) if ("bucket_start" in b) rows.set(start, { data: b as unknown as JsonObject, sender: null });
    this.applied = new Set(saved.applied);
    for (const table of [this.records, this.days, this.deleted]) for (const rows of table.values()) for (const row of rows.values()) row.at = stamp(row.at);
    this.highest = saved.highest ? { seq: saved.highest.seq, at: stamp(saved.highest.at), began: stamp(saved.highest.began) } : null;
  }

  // Stores what a payload carries; body is the bytes it arrived as. A heartbeat needs no case of
  // its own: it carries a writeback block and nothing to store. A payload that has deletions or
  // records next to that block is not one, and is applied like any other.
  apply(payload: JsonObject, body: Buffer): void {
    const origin = this.install({
      seq: sequence(payload.sequence),
      at: instant(payload.timestamp),
      source: typeof payload.source === "string" ? payload.source : null,
    });
    const stored = new Set<string>(); // what this payload stored, so its own records never replace each other
    const buckets: [string, JsonObject][] = [];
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
      for (const [key, item] of buckets) this.bucket(key, item, origin);
    }
    if (this.path) {
      const saved = {
        records: toObject(this.records), days: toObject(this.days), deleted: toObject(this.deleted),
        buckets: toObject(this.buckets), applied: [...this.applied], highest: this.highest,
      };
      // Write a new file and move it over the old one, so a crash never leaves half a file.
      const text = JSON.stringify(saved, (_name, value) => (typeof value === "bigint" ? String(value) : value));
      writeFileSync(this.path + ".tmp", text, { mode: 0o600 }); // health data: owner only
      renameSync(this.path + ".tmp", this.path);
    }
  }

  // Which install a payload is of, and with that whether its sequence still says anything.
  // sequence starts again at 1 after a reinstall. A payload with a lower sequence than the highest
  // applied but a later timestamp comes from a new install (R19): forget the stored sequence
  // numbers, and remember its timestamp as the start of the install. A late payload keeps the
  // timestamp it was built with, so it never looks new. A payload with a sequence that was built
  // before that start is of an earlier install (R38): its sequence compares with nothing and does
  // not count as the highest, and its timestamp decides what it may replace.
  private install(origin: Origin): Origin {
    const { seq, at } = origin;
    if (seq === null || at === null) return origin;
    let began = this.highest?.began ?? null;
    if (began !== null && at < began) return { ...origin, seq: null, earlier: true };
    if (this.highest !== null && seq < this.highest.seq) {
      if (this.highest.at === null || at <= this.highest.at) return origin; // a late payload of this install
      for (const table of [this.records, this.days, this.deleted]) for (const rows of table.values()) for (const row of rows.values()) row.seq = null;
      began = at;
    }
    this.highest = { seq, at, began };
    return origin;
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
      if (!newer(row, origin)) continue; // a copy from a newer payload than this deletion stays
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

  private day(key: string, day: JsonObject, origin: Origin): void {
    const rows = inner(this.days, key);
    const stored = rows.get(day.date as string);
    if (stored && !newer(stored, origin)) return;
    const held = stored?.data ?? {};
    if (key === "daily_totals") {
      // A field left out is unknown, not 0 (iOS leaves one out when its query failed): keep the stored one.
      day = { ...held, ...day };
    } else if (key === "screen_time" && !("slots" in day)) {
      // A day without slots is one this payload does not cover: keep the stored quarters.
      for (const k of ["slot_minutes", "slots"]) if (k in held) day = { ...day, [k]: held[k] };
    }
    rows.set(day.date as string, { seq: origin.seq, at: origin.at, data: day, sender: origin.source });
  }

  // A window that comes again replaces the stored one when it says complete, and adds to it otherwise.
  private bucket(type: string, bucket: JsonObject, origin: Origin): void {
    const rows = inner(this.buckets, type);
    const stored = rows.get(bucket.bucket_start as string);
    const data = stored && bucket.complete !== true ? combine(stored.data, bucket) : bucket;
    rows.set(bucket.bucket_start as string, { data, sender: origin.source });
  }

  private record(type: string, record: JsonObject, origin: Origin, fresh: Set<string>): void {
    const uuid = record.uuid as string;
    const seq = origin.seq;
    const rows = inner(this.records, type);
    const stored = rows.get(uuid);
    if (this.deletedLater(type, uuid, origin) || (stored && !newer(stored, origin))) return;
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
      const older = this.olderCopies(type, rows, record, origin, fresh);
      if (older === null) return;
      for (const id of older) rows.delete(id);
    }
    rows.set(uuid, { seq, at: origin.at, data: record, sender: origin.source });
    fresh.add(`${type}/${uuid}`);
  }

  // The uuids of stored records this one replaces, or null when a newer one already covers its time.
  private olderCopies(type: string, rows: Map<string, Row>, record: JsonObject, origin: Origin, fresh: Set<string>): string[] | null {
    const mine = span(type, record);
    const found: string[] = [];
    for (const [id, row] of rows) {
      const theirs = span(type, row.data);
      if (id === record.uuid || fresh.has(`${type}/${id}`) || !mine || !theirs || row.data.source !== record.source) continue;
      if (mine[0] <= theirs[1] && theirs[0] <= mine[1]) {
        if (!newer(row, origin)) return null;
        found.push(id);
      }
    }
    return found;
  }

  // What is stored, in the shape of a case's state in vectors/payloads.json.
  state(): State {
    const view = (table: Table<{ data: JsonObject }>) =>
      Object.fromEntries([...table].filter(([, m]) => m.size > 0)
        .map(([k, m]) => [k, Object.fromEntries([...m].map(([id, row]) => [id, row.data]))]));
    return { records: view(this.records), days: view(this.days), buckets: view(this.buckets) };
  }

  // Heart rate variability as one series per method, never mixed: Android's figure is RMSSD and the
  // iPhone's SDNN. A record or a bucket says which in method; one that does not is read by the
  // source of its payload, and under "unknown" when that is another sender's.
  hrv(): Map<string, JsonObject[]> {
    const out = new Map<string, JsonObject[]>();
    for (const table of [this.records, this.buckets]) {
      for (const row of table.get("heart_rate_variability")?.values() ?? []) {
        const method = typeof row.data.method === "string" ? row.data.method : HRV_METHOD.get(row.sender ?? "") ?? "unknown";
        out.set(method, [...(out.get(method) ?? []), row.data]);
      }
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
        const counts = Object.entries(payload ?? {}).filter(([k, v]) => Array.isArray(v) && KEY.test(k)).map(([k, v]) => `${k}=${(v as Json[]).length}`);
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
      if (payload.test !== true) { // a test ping carries no data
        try {
          store.apply(payload, body);
        } catch (error) {
          // A fault here is ours, not the sender's: the app tries a 500 again, a closed socket says nothing.
          console.error(error);
          return done(500, { error: "the receiver failed on this payload" });
        }
      }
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
    const methods = [...store.hrv()].flatMap(([method, series]) => series.map((value) => [value.uuid ?? value.bucket_start, method]));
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
