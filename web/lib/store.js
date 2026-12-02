// Private Vercel Blob as the control room's durable store. Nothing here is public: media are served by short-lived presigned URLs.
import { put, get, head, issueSignedToken, presignUrl } from '@vercel/blob';
import crypto from 'node:crypto';

const ACCESS = 'private';

export async function readJSON(pathname, fallback) {
  try {
    const r = await get(pathname, { access: ACCESS, useCache: false });
    if (!r) return fallback;
    const txt = await new Response(r.stream).text();
    return JSON.parse(txt);
  } catch (e) {
    if (String(e && e.name).includes('NotFound') || String(e).includes('not found')) return fallback;
    throw e;
  }
}

export async function writeJSON(pathname, data) {
  await put(pathname, JSON.stringify(data), { access: ACCESS, addRandomSuffix: false, allowOverwrite: true,
    contentType: 'application/json', cacheControlMaxAge: 0 });
}

// One store-wide read token, cached per instance; every media URL is then presigned locally (no API call per file).
let readTok = null, readTokUntil = 0;
export async function signedGet(pathname, hours = 6) {
  const need = Date.now() + hours * 3600e3;
  if (!readTok || readTokUntil < need + 600e3) {
    readTokUntil = Date.now() + 12 * 3600e3;
    readTok = await issueSignedToken({ operations: ['get', 'head'], validUntil: readTokUntil });
  }
  const { presignedUrl } = await presignUrl(readTok, { operation: 'get', pathname, validUntil: need, access: ACCESS });
  return presignedUrl;
}

export async function signedPut(pathname, contentType, maxBytes = 500e6) {
  const validUntil = Date.now() + 3600e3;
  const tok = await issueSignedToken({ pathname, operations: ['put'], validUntil, maximumSizeInBytes: maxBytes });
  const { presignedUrl } = await presignUrl(tok, { operation: 'put', pathname, validUntil, access: ACCESS,
    allowOverwrite: true, addRandomSuffix: false, allowedContentTypes: [contentType] });
  return presignedUrl;
}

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
  projects: 'state/projects.json', logs: (d) => `state/logs/${d}.json`, catalog: (n) => `state/catalog/${n}.json`,
  done: 'state/done.json', ai: 'state/ai_tasks.json', notify: 'state/notifications.json', usage: 'state/usage.json',
  watchdog: 'state/watchdog.json',
};
export const CATALOGS = ['agents', 'targets', 'sfx', 'videos', 'channel', 'traffic', 'files', 'tools', 'performance'];

// ---------- the control-room database: ONE private JSON document ----------
// Vercel Blob's free tier counts every put/list as an "advanced operation" (2,000 a month) and every uncached read
// as a "simple operation" (10,000 a month). Keeping all small state in one document makes each update one write
// and each dashboard refresh one read. Media files stay as separate blobs.
export const DB = 'state/db.json';
const EMPTY = () => ({ v: 1, run: {}, control: {}, requests: [], media: [], projects: {}, done: [], ai: [], notify: [], recent: [],
  catalog: {}, seeded: null, watchdog: { days: {} }, usage: [], ops: {} });
let memo = null; // { db, etag, at }
async function migrate() {
  // first use: fold the older one-file-per-thing layout into the document (reads only, once)
  const db = EMPTY();
  const day = new Date().toISOString().slice(0, 10);
  const [run, control, req, media, projects, done, ai, notes, seeded, log, ...cats] = await Promise.all([
    readJSON(P.run, {}), readJSON(P.control, {}), readJSON(P.requests, { items: [] }), readJSON(P.media, { items: [] }),
    readJSON(P.projects, {}), readJSON(P.done, { slugs: [] }), readJSON(P.ai, { items: [] }), readJSON(P.notify, { items: [] }),
    readJSON('state/seeded.json', null), readJSON(P.logs(day), { items: [] }), ...CATALOGS.map((c) => readJSON(P.catalog(c), null))]);
  Object.assign(db, { run, control, requests: req.items, media: media.items, projects, done: done.slugs, ai: ai.items, notify: notes.items,
    seeded: seeded ? seeded.at || true : null, recent: log.items.slice(-300) });
  CATALOGS.forEach((c, i) => { if (cats[i]) db.catalog[c] = cats[i]; });
  return db;
}
export async function loadDB(maxAgeMs = 0) {
  if (memo && Date.now() - memo.at < maxAgeMs) return memo.db;
  const r = await get(DB, { access: ACCESS, useCache: false, ...(memo ? { ifNoneMatch: memo.etag } : {}) });
  if (r && r.statusCode === 304 && memo) { memo.at = Date.now(); return memo.db; }
  if (!r) { const db = await migrate(); memo = { db, etag: null, at: Date.now() }; return db; }
  const db = { ...EMPTY(), ...JSON.parse(await new Response(r.stream).text()) };
  memo = { db, etag: r.blob.etag, at: Date.now() };
  return db;
}
// read-modify-write with an etag check, so the worker and the dashboard never overwrite each other's changes
export async function updateDB(fn) {
  for (let i = 0; i < 6; i++) {
    // The version tag comes from head() (the form put's ifMatch expects), taken BEFORE the data is read:
    // if another write lands in between, our tag is older than the data and the conditional write retries.
    let etag = null;
    try { etag = (await head(DB)).etag || null; } catch (e) { if (!/not.?found/i.test(String(e && (e.name + e.message)))) throw e; }
    const base = await loadDB(0);
    const db = structuredClone(base); // each attempt edits its own copy, so a retry never repeats another write's changes
    const out = await fn(db);
    db.ops = db.ops || {}; const m = new Date().toISOString().slice(0, 7); db.ops[m] = (db.ops[m] || 0) + 1; // our own write counter
    try {
      const r = await put(DB, JSON.stringify(db), { access: ACCESS, addRandomSuffix: false, allowOverwrite: true,
        contentType: 'application/json', cacheControlMaxAge: 0, ...(etag ? { ifMatch: etag } : {}) });
      memo = { db, etag: r.etag, at: Date.now() };
      return out;
    } catch (e) {
      memo = null;
      if (!/precondition|412/i.test(String(e && (e.name + ' ' + e.message)))) throw e;
      await new Promise((r) => setTimeout(r, 150 + Math.random() * 400));
    }
  }
  throw new Error('database busy, try again');
}
export function note(db, n) {
  db.notify.unshift({ id: crypto.randomUUID(), at: nowIso(), level: n.level || 'info', title: String(n.title || '').slice(0, 200),
    body: String(n.body || '').slice(0, 400), slug: n.slug || null });
  db.notify = db.notify.slice(0, 100);
}
export async function addNotes(items) { await updateDB((db) => { items.forEach((n) => note(db, n)); }); }
