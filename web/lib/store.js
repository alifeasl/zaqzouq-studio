// The control room's durable store: a free Supabase project (Postgres + private Storage), reached over its REST API
// with the service key, which lives only in this server's environment. Media are served by short-lived signed URLs.
// (Moved from Vercel Blob after its free monthly operation quota suspended the store on 2026-12-02.)
import crypto from 'node:crypto';

const SB = () => (process.env.SUPABASE_URL || '').replace(/\/$/, '');
const KEY = () => process.env.SUPABASE_SERVICE_KEY || '';
export const BUCKET = 'zaqzouq';
// new-style secret keys (sb_secret_...) go in the apikey header only; legacy service_role JWTs also as Bearer
function hdr(extra = {}) { const k = KEY(); return k.startsWith('sb_') ? { apikey: k, ...extra } : { apikey: k, Authorization: `Bearer ${k}`, ...extra }; }
export const configured = () => !!(SB() && KEY());
export async function sb(path, opts = {}) {
  if (!configured()) { const e = new Error('store not configured: SUPABASE_URL / SUPABASE_SERVICE_KEY missing'); e.status = 503; throw e; }
  const r = await fetch(SB() + path, { ...opts, headers: hdr(opts.headers || {}) });
  if (!r.ok) {
    const t = await r.text().catch(() => '');
    const e = new Error(`supabase ${r.status}: ${t.slice(0, 300)}`); e.status = r.status; e.body = t; throw e;
  }
  const ct = r.headers.get('content-type') || '';
  return ct.includes('json') ? r.json() : r.text();
}
const encPath = (p) => p.split('/').map(encodeURIComponent).join('/');

// ---------- key/value rows (the database document, daily logs, backups) ----------
export async function kvGet(key, select = 'value,rev') {
  const rows = await sb(`/rest/v1/zq_kv?key=eq.${encodeURIComponent(key)}&select=${select}`);
  return rows[0] || null;
}
export async function readJSON(key, fallback) { const r = await kvGet(key); return r ? r.value : fallback; }
export async function writeJSON(key, value) {
  await sb('/rest/v1/zq_kv?on_conflict=key', { method: 'POST', headers: { 'Content-Type': 'application/json', Prefer: 'resolution=merge-duplicates,return=minimal' },
    body: JSON.stringify({ key, value, updated_at: new Date().toISOString() }) });
}

// ---------- media: signed URLs ----------
export async function signedGet(pathname, hours = 6) {
  const j = await sb(`/storage/v1/object/sign/${BUCKET}/${encPath(pathname)}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ expiresIn: Math.round(hours * 3600) }) });
  return SB() + '/storage/v1' + j.signedURL;
}
// many URLs in one request (the page signs every media file it lists)
export async function signMany(paths, hours = 6) {
  if (!paths.length) return {};
  const j = await sb(`/storage/v1/object/sign/${BUCKET}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ expiresIn: Math.round(hours * 3600), paths }) });
  const out = {};
  for (const x of j) if (x.signedURL && !x.error) out[x.path] = SB() + '/storage/v1' + x.signedURL;
  return out;
}
export async function signedPut(pathname) {
  const j = await sb(`/storage/v1/object/upload/sign/${BUCKET}/${encPath(pathname)}`, { method: 'POST', headers: { 'x-upsert': 'true' } });
  return SB() + '/storage/v1' + j.url;
}
export async function listPrefix(prefix) {
  const dir = prefix.replace(/\/$/, '');
  const items = []; let offset = 0;
  for (;;) {
    const j = await sb(`/storage/v1/object/list/${BUCKET}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ prefix: dir, limit: 1000, offset }) });
    items.push(...j.filter((x) => x.id).map((x) => ({ pathname: `${dir}/${x.name}`, size: (x.metadata && x.metadata.size) || 0, uploadedAt: x.updated_at || x.created_at })));
    if (j.length < 1000) break; offset += 1000;
  }
  return items;
}
export async function exists(pathname) {
  try { await signedGet(pathname, 0.05); return true; } catch (e) { if (e.status === 400 || e.status === 404) return false; throw e; }
}
export async function storageUsage() { return sb('/rest/v1/rpc/zq_storage_usage', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }); }

// ---------- auth ----------
const SECRET = () => process.env.SESSION_SECRET || '';
function hmac(s) { return crypto.createHmac('sha256', SECRET()).update(s).digest('base64url'); }

export function makeSession() {
  const exp = Date.now() + 30 * 864e5;
  const v = `owner.${exp}`;
  return `${v}.${hmac(v)}`;
}
export function isOwner(req) {
  const c = (req.headers.cookie || '').split(';').map((x) => x.trim()).find((x) => x.startsWith('zq_session='));
  if (!c || !SECRET()) return false;
  const [who, exp, sig] = decodeURIComponent(c.slice(11)).split('.');
  if (!sig || who !== 'owner' || Number(exp) < Date.now()) return false;
  const want = hmac(`${who}.${exp}`);
  return want.length === sig.length && crypto.timingSafeEqual(Buffer.from(want), Buffer.from(sig));
}
// The worker proves who it is with either a shared secret (a PC worker) or a GitHub Actions OIDC token
// issued to this repository only (no secret to copy anywhere).
let jwks = null, jwksAt = 0;
async function githubKey(kid) {
  if (!jwks || Date.now() - jwksAt > 3600e3) {
    jwks = await (await fetch('https://token.actions.githubusercontent.com/.well-known/jwks')).json();
    jwksAt = Date.now();
  }
  const k = jwks.keys.find((x) => x.kid === kid);
  return k ? crypto.createPublicKey({ key: k, format: 'jwk' }) : null;
}
async function verifyGithubOidc(token) {
  const [h, p, sig] = token.split('.');
  if (!sig) return false;
  const head = JSON.parse(Buffer.from(h, 'base64url').toString());
  const claims = JSON.parse(Buffer.from(p, 'base64url').toString());
  if (head.alg !== 'RS256') return false;
  const key = await githubKey(head.kid);
  if (!key) return false;
  const ok = crypto.verify('RSA-SHA256', Buffer.from(`${h}.${p}`), key, Buffer.from(sig, 'base64url'));
  const now = Date.now() / 1000;
  return ok && claims.iss === 'https://token.actions.githubusercontent.com' && claims.aud === 'zaqzouq-control'
    && claims.repository === process.env.GH_REPO && claims.exp > now && claims.nbf <= now + 60;
}
export async function isWorker(req) {
  const h = req.headers.authorization || '';
  const got = h.startsWith('Bearer ') ? h.slice(7) : '';
  const want = process.env.WORKER_SECRET || '';
  if (want.length > 20 && got.length === want.length && crypto.timingSafeEqual(Buffer.from(got), Buffer.from(want))) return true;
  try { return got.split('.').length === 3 && process.env.GH_REPO ? await verifyGithubOidc(got) : false; } catch (e) { return false; }
}
export function checkPassword(p) {
  const want = process.env.DASHBOARD_PASSWORD || '';
  const a = crypto.createHash('sha256').update(String(p || '')).digest();
  const b = crypto.createHash('sha256').update(want).digest();
  return want.length >= 8 && crypto.timingSafeEqual(a, b);
}
export async function body(req) {
  if (req.body && typeof req.body === 'object') return req.body;
  const chunks = [];
  for await (const c of req) chunks.push(c);
  const t = Buffer.concat(chunks).toString('utf8');
  return t ? JSON.parse(t) : {};
}
export const nowIso = () => new Date().toISOString().replace(/\.\d+Z$/, 'Z');

// ---------- state shape ----------
export const P = {
  run: 'state/run.json', control: 'state/control.json', requests: 'state/requests.json', media: 'state/media.json',
  projects: 'state/projects.json', logs: (d) => `log:${d}`, catalog: (n) => `state/catalog/${n}.json`,
  done: 'state/done.json', ai: 'state/ai_tasks.json', notify: 'state/notifications.json', usage: 'state/usage.json',
  watchdog: 'state/watchdog.json',
};
export const CATALOGS = ['agents', 'targets', 'sfx', 'videos', 'channel', 'traffic', 'files', 'tools', 'performance'];

// ---------- the control-room database: ONE JSON document in Postgres (row key 'db') ----------
// Updates are optimistic: the row's rev must still match, otherwise another writer got there first and we retry.
// A daily write budget in the document itself stops runaway writes long before any free-plan limit.
export const DB = 'db';
const DAILY_WRITE_CAP = 4000;
const EMPTY = () => ({ v: 2, run: {}, control: {}, requests: [], media: [], projects: {}, done: [], ai: [], notify: [], recent: [],
  catalog: {}, seeded: null, watchdog: { days: {} }, usage: [], ops: {} });
let memo = null; // { db, rev, at }
export async function loadDB(maxAgeMs = 0) {
  if (memo && Date.now() - memo.at < maxAgeMs) return memo.db;
  const row = await kvGet(DB);
  const db = { ...EMPTY(), ...(row ? row.value : {}) };
  memo = { db, rev: row ? Number(row.rev) : null, at: Date.now() };
  return db;
}
// only the parts the live view needs (keeps database egress small)
export async function loadLive() {
  const row = await kvGet(DB, 'run:value->run,control:value->control,requests:value->requests,recent:value->recent,notify:value->notify,watchdog:value->watchdog');
  return row || {};
}
// optimistic read-modify-write of any key/value row: the PATCH only lands if rev is unchanged, otherwise retry
export async function updateKey(key, fn, empty = () => ({}), onWrite = null) {
  for (let i = 0; i < 8; i++) {
    const row = await kvGet(key);
    const value = { ...empty(), ...(row ? row.value : {}) };
    const rev = row ? Number(row.rev) : null;
    const out = await fn(value);
    if (onWrite) onWrite(value);
    if (rev === null) {
      try {
        await sb('/rest/v1/zq_kv', { method: 'POST', headers: { 'Content-Type': 'application/json', Prefer: 'return=minimal' }, body: JSON.stringify({ key, value, rev: 1 }) });
        return { out, value, rev: 1 };
      } catch (e) { if (e.status !== 409) throw e; }
    } else {
      const upd = await sb(`/rest/v1/zq_kv?key=eq.${encodeURIComponent(key)}&rev=eq.${rev}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json', Prefer: 'return=representation' },
        body: JSON.stringify({ value, rev: rev + 1, updated_at: new Date().toISOString() }) });
      if (Array.isArray(upd) && upd.length === 1) return { out, value, rev: rev + 1 };
    }
    await new Promise((r) => setTimeout(r, Math.min(3000, 100 * 2 ** i) * (0.5 + Math.random())));  // exponential backoff with jitter
  }
  throw new Error('database busy, try again');
}
export async function updateDB(fn) {
  const day = new Date().toISOString().slice(0, 10), month = day.slice(0, 7);
  const r = await updateKey(DB, async (db) => {
    db.ops = db.ops || {};
    if ((db.ops[day] || 0) >= DAILY_WRITE_CAP) throw new Error('daily write budget reached; writes resume tomorrow');
    return fn(db);
  }, EMPTY, (db) => {
    db.ops[month] = (db.ops[month] || 0) + 1; db.ops[day] = (db.ops[day] || 0) + 1;
    for (const k of Object.keys(db.ops)) if (k.length === 10 && k < new Date(Date.now() - 14 * 864e5).toISOString().slice(0, 10)) delete db.ops[k];
  });
  memo = { db: r.value, rev: r.rev, at: Date.now() };
  return r.out;
}
// a task accepted by a worker that died (no heartbeat for 45 min) goes back to pending, so it is resumed, not lost
export function requeueStuck(db, now = Date.now()) {
  const hb = db.run && db.run.heartbeat_at ? Date.parse(db.run.heartbeat_at) : 0;
  const workerAlive = db.run && db.run.status === 'running' && now - hb < 45 * 60e3;
  let n = 0;
  if (!workerAlive) for (const q of db.requests || []) {
    if (q.status === 'accepted' && now - Date.parse(q.updated_at || q.at) > 45 * 60e3) { q.status = 'pending'; q.result = 'أُعيد للقائمة بعد توقف المحرك'; q.requeued = (q.requeued || 0) + 1; n++; }
  }
  return n;
}
export function note(db, n) {
  db.notify.unshift({ id: crypto.randomUUID(), at: nowIso(), level: n.level || 'info', title: String(n.title || '').slice(0, 200),
    body: String(n.body || '').slice(0, 400), slug: n.slug || null });
  db.notify = db.notify.slice(0, 100);
}
export async function addNotes(items) { await updateDB((db) => { items.forEach((n) => note(db, n)); }); }
export async function backupDB(day) {
  const row = await kvGet(DB);
  if (row) await writeJSON(`backup:${day}`, row.value);
  const cutoff = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
  await sb(`/rest/v1/zq_kv?key=like.backup:*&key=lt.backup:${cutoff}`, { method: 'DELETE', headers: { Prefer: 'return=minimal' } });
  return { key: `backup:${day}` };
}

// ---------- central tables (queryable history next to the live document) ----------
export async function insertRows(table, rows, onConflict) {
  if (!rows || !rows.length) return;
  await sb(`/rest/v1/${table}${onConflict ? `?on_conflict=${onConflict}` : ''}`, { method: 'POST',
    headers: { 'Content-Type': 'application/json', Prefer: `${onConflict ? 'resolution=merge-duplicates,' : ''}return=minimal` }, body: JSON.stringify(rows) });
}
export async function patchRows(table, filter, patch) {
  await sb(`/rest/v1/${table}?${filter}`, { method: 'PATCH', headers: { 'Content-Type': 'application/json', Prefer: 'return=minimal' }, body: JSON.stringify(patch) });
}

// ---------- resource budget: 70% warn, 85% reduce optional work, 90% stop work that consumes quota ----------
export const LIMITS = { storage_bytes: 1e9, db_bytes: 500e6, daily_writes: DAILY_WRITE_CAP, gh_cache_bytes: 10e9 };
let budgetMemo = null;
export async function budget(maxAgeMs = 10 * 60e3) {
  if (budgetMemo && Date.now() - budgetMemo.at < maxAgeMs) return budgetMemo.v;
  const u = await storageUsage();
  const db = await loadDB(60e3);
  const day = new Date().toISOString().slice(0, 10);
  const ratios = { storage: u.bytes / LIMITS.storage_bytes, database: (u.db_bytes || 0) / LIMITS.db_bytes, writes_today: ((db.ops || {})[day] || 0) / LIMITS.daily_writes };
  const worst = Math.max(...Object.values(ratios));
  const level = worst >= 0.9 ? 'stop' : worst >= 0.85 ? 'reduce' : worst >= 0.7 ? 'warn' : 'ok';
  const v = { level, ratios: Object.fromEntries(Object.entries(ratios).map(([k, x]) => [k, Math.round(x * 1000) / 10])), usage: u,
    note: 'egress (5 GB/month on the free plan) is not readable without a Supabase management token; check it in the Supabase dashboard' };
  budgetMemo = { v, at: Date.now() };
  return v;
}
