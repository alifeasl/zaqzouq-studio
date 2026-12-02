// GitHub Actions status for the control room (public repository API; cached in memory for 60 s per instance).
import { isOwner, loadDB } from '../lib/store.js';
let cache = null, at = 0;
async function gh(path) {
  const h = { Accept: 'application/vnd.github+json', 'User-Agent': 'zaqzouq-control' };
  if (process.env.GH_READ_TOKEN) h.Authorization = `Bearer ${process.env.GH_READ_TOKEN}`;
  const r = await fetch(`https://api.github.com/repos/${process.env.GH_REPO}${path}`, { headers: h });
  if (!r.ok) throw new Error(`GitHub ${r.status}`);
  return r.json();
}
export default async function handler(req, res) {
  if (!isOwner(req)) return res.status(401).json({ error: 'login required' });
  res.setHeader('Cache-Control', 'no-store');
  if (cache && Date.now() - at < 120e3) return res.json({ ...cache, cached_s: Math.round((Date.now() - at) / 1000) });
  const out = { repo: process.env.GH_REPO, fetched_at: new Date().toISOString() };
  try {
    const month = new Date().toISOString().slice(0, 7);
    const runs = await gh(`/actions/runs?per_page=50&created=>=${month}-01`);
    out.runs = runs.workflow_runs.map((r) => ({ id: r.id, event: r.event, status: r.status, conclusion: r.conclusion, created_at: r.created_at,
      updated_at: r.updated_at, run_started_at: r.run_started_at, url: r.html_url,
      seconds: r.run_started_at ? Math.max(0, (new Date(r.status === 'completed' ? r.updated_at : Date.now()) - new Date(r.run_started_at)) / 1000) : null }));
    out.month = { runs: runs.total_count, listed: out.runs.length, minutes_listed: Math.round(out.runs.reduce((a, r) => a + (r.seconds || 0), 0) / 60) };
    try { const c = await gh('/actions/cache/usage'); out.cache = { bytes: c.active_caches_size_in_bytes, count: c.active_caches_count }; } catch (e) { out.cache = null; }
    try { const rp = await gh(''); out.visibility = rp.visibility; } catch (e) { out.visibility = null; }
  } catch (e) { out.error = String(e.message || e); }
  // store size: from the media records (no list call; list() is a paid-tier "advanced operation" beyond the free quota)
  try {
    const db = await loadDB(30e3);
    out.store = { files: db.media.length, bytes: db.media.reduce((a, m) => a + (m.size || 0), 0), from: 'media records' };
    const last = (db.usage || [])[0]; if (last && last.store && last.store.bytes) out.store = { ...last.store, from: `daily count ${last.day}` };
    out.usage = (db.usage || []).slice(0, 30);
    out.db_writes = db.ops || {};
    out.watchdog = db.watchdog || null;
  } catch (e) { out.store = null; }
  cache = out; at = Date.now();
  res.json(out);
}
