// Vercel Cron (free tier, daily) — the studio's watchdog. Runs without Claude and without GitHub's own scheduler:
//  1. detects that today's episode did not start / finish on time and wakes the engine (workflow_dispatch) within a retry limit
//  2. writes the daily usage record: GitHub Actions runs and minutes, cache size, private store size, AI (Claude) tasks
//  3. backs up the control-room database document to a 'backup:YYYY-MM-DD' row and keeps the last 30 days of backups
//  4. leaves a notification in the control room for anything the owner should know
import { loadDB, updateDB, nowIso, note, storageUsage, backupDB, budget, insertRows, sb } from '../../lib/store.js';

const REPO = () => process.env.GH_REPO;
const baghdad = (d = new Date()) => new Date(d.getTime() + 3 * 3600e3).toISOString().slice(0, 10);
const MAX_WAKES_PER_DAY = 3;

async function gh(path, opts = {}) {
  const h = { Accept: 'application/vnd.github+json', 'User-Agent': 'zaqzouq-control', ...(opts.headers || {}) };
  const tok = opts.write ? process.env.GH_DISPATCH_TOKEN : (process.env.GH_READ_TOKEN || process.env.GH_DISPATCH_TOKEN);
  if (tok) h.Authorization = `Bearer ${tok}`;
  return fetch(`https://api.github.com/repos/${REPO()}${path}`, { ...opts, headers: h });
}

async function usage(day, db) {
  const out = { day, at: nowIso() };
  try {
    const r = await gh(`/actions/runs?per_page=100&created=${day}`);
    if (r.ok) {
      const j = await r.json();
      const runs = j.workflow_runs || [];
      const secs = runs.reduce((a, x) => a + (x.run_started_at && x.status === 'completed' ? Math.max(0, (new Date(x.updated_at) - new Date(x.run_started_at)) / 1000) : 0), 0);
      out.actions = { runs: j.total_count, by_event: runs.reduce((a, x) => ({ ...a, [x.event]: (a[x.event] || 0) + 1 }), {}),
        success: runs.filter((x) => x.conclusion === 'success').length, failure: runs.filter((x) => x.conclusion === 'failure').length,
        minutes: Math.round(secs / 60), billable_minutes: 0, note: 'public repository: standard runners are free' };
    } else out.actions = { error: `GitHub ${r.status}` };
    const c = await gh('/actions/cache/usage');
    if (c.ok) { const j = await c.json(); out.cache = { bytes: j.active_caches_size_in_bytes, count: j.active_caches_count, limit_bytes: 10e9 }; }
  } catch (e) { out.actions = { error: String(e.message || e) }; }
  try { const u = await storageUsage(); out.store = { files: u.files, bytes: u.bytes, free_tier_bytes: 1e9, note: 'Supabase free plan: 1 GB files, 5 GB egress a month' }; }
  catch (e) { out.store = { error: String(e.message || e) }; }
  out.ai_tasks = { total: db.ai.length, pending: db.ai.filter((x) => x.status === 'pending').length,
    note: 'Claude tokens are spent only by the weekly creative task; the engine itself uses no AI tokens' };
  out.db_writes_month = (db.ops || {})[day.slice(0, 7)] || 0;
  return out;
}

const backup = (day) => backupDB(day);

export default async function handler(req, res) {
  const secret = process.env.CRON_SECRET;
  if (!secret || req.headers.authorization !== `Bearer ${secret}`) return res.status(401).json({ ok: false });
  const today = baghdad();
  const db0 = await loadDB(0);
  const run = db0.run || {}, control = db0.control || {};
  const rec = { wakes: 0, checks: 0, ...((db0.watchdog.days || {})[today] || {}) };
  rec.checks += 1; rec.last_check = nowIso();
  const notes = [];

  const beatAge = run.heartbeat_at ? (Date.now() - new Date(run.heartbeat_at)) / 60e3 : Infinity;
  const running = run.status === 'running' && beatAge < 15;
  let action = 'none';
  if (run.last_success_day === today) action = 'ok';
  else if (control.paused) action = 'paused';
  else if (running) action = 'running';
  else if (rec.wakes >= MAX_WAKES_PER_DAY) action = 'limit';
  else if (!process.env.GH_DISPATCH_TOKEN) action = 'no_token';
  else {
    const g = await gh('/actions/workflows/produce.yml/dispatches', { method: 'POST', write: true, body: JSON.stringify({ ref: 'main', inputs: { reason: 'watchdog' } }) });
    action = g.status === 204 ? 'woke' : `dispatch_failed_${g.status}`;
    if (g.status === 204) rec.wakes += 1;
  }
  rec.last_action = action;
  if (action === 'woke') notes.push({ level: 'warn', title: 'المراقب: إنتاج اليوم لم يبدأ في موعده', body: `أُعيد تشغيل المحرك تلقائياً (محاولة ${rec.wakes} من ${MAX_WAKES_PER_DAY})` });
  if (action === 'no_token') notes.push({ level: 'bad', title: 'المراقب: إنتاج اليوم لم يكتمل بعد', body: 'لا يستطيع المراقب إيقاظ المحرك بدون مفتاح التشغيل (GH_DISPATCH_TOKEN)؛ ينتظر دورة GitHub المجدولة' });
  if (action === 'limit') notes.push({ level: 'bad', title: 'المراقب: بلغت إعادة المحاولة حدها اليومي', body: 'لم يكتمل إنتاج اليوم بعد 3 محاولات؛ راجع سجل الأخطاء' });
  if (action.startsWith('dispatch_failed')) notes.push({ level: 'bad', title: 'المراقب: تعذّر إيقاظ المحرك', body: action });

  const out = { ok: true, today, action };
  let u = null;
  if (!rec.usage_done) {
    u = await usage(new Date(Date.now() - 864e5).toISOString().slice(0, 10), db0);
    try { out.backup = await backup(today); } catch (e) { out.backup = { error: String(e.message || e) }; }
    u.backup = out.backup;
    rec.usage_done = true;
        try { const b = await budget(0); u.budget = b; if (b.level !== 'ok') notes.push({ level: b.level === 'warn' ? 'warn' : 'bad', title: `الموارد عند مستوى ${({ warn: 'تحذير (70%)', reduce: 'تقليل (85%)', stop: 'إيقاف (90%)' })[b.level] || b.level}`, body: JSON.stringify(b.ratios) }); } catch (e) { u.budget = { error: String(e.message || e) }; }
    try { u.prune = await sb('/rest/v1/rpc/zq_prune', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }); } catch (e) { u.prune = { error: String(e.message || e).slice(0, 200) }; }
    try { await insertRows('zq_usage', [{ day: u.day, data: u, updated_at: nowIso() }], 'day'); } catch (e) { /* the document copy below still keeps it */ }
    out.usage = u;
  }
  await updateDB((db) => {
    db.watchdog = db.watchdog || { days: {} };
    db.watchdog.days = Object.fromEntries(Object.entries({ ...(db.watchdog.days || {}), [today]: rec }).sort().slice(-30));
    db.watchdog.last = { at: nowIso(), action, day: today };
    if (u) db.usage = [u, ...(db.usage || []).filter((d) => d.day !== u.day)].slice(0, 90);
    notes.forEach((n) => note(db, n));
  });
  res.json(out);
}
