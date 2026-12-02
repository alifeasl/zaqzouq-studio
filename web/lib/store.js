// Private Vercel Blob as the control room's durable store. Nothing here is public: media are served by short-lived presigned URLs.
import { put, get, issueSignedToken, presignUrl } from '@vercel/blob';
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

export async function signedGet(pathname, hours = 6) {
  const validUntil = Date.now() + hours * 3600e3;
  const tok = await issueSignedToken({ pathname, operations: ['get', 'head'], validUntil });
  const { presignedUrl } = await presignUrl(tok, { operation: 'get', pathname, validUntil, access: ACCESS });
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
  done: 'state/done.json', ai: 'state/ai_tasks.json',
};
export const CATALOGS = ['agents', 'targets', 'sfx', 'videos', 'channel', 'traffic', 'files', 'tools'];
