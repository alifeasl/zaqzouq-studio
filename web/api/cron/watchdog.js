// Vercel Cron (free tier, daily) — the studio's watchdog. Runs without Claude and without GitHub's own scheduler:
//  1. detects that today's episode did not start / finish on time and wakes the engine (workflow_dispatch) within a retry limit
//  2. writes the daily usage record: GitHub Actions runs and minutes, cache size, private store size, AI (Claude) tasks
//  3. backs up the control-room database (state/db.json) to backups/YYYY-MM-DD.json and keeps the last 30 days of backups
//  4. leaves a notification in the control room for anything the owner should know
import { loadDB, updateDB, nowIso, note, DB } from '../../lib/store.js';
import { list, copy, del } from '@vercel/blob';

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
    // runs created on this UTC day (the cron runs shortly after the Baghdad day starts, so "yesterday" in UTC is the full day)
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
  try {
    let n = 0, bytes = 0, cursor;
    do { const r = await list({ cursor, limit: 1000 }); n += r.blobs.length; bytes += r.blobs.reduce((a, b) => a + b.size, 0); cursor = r.hasMore ? r.cursor : null; } while (cursor);
    out.store = { files: n, bytes, free_tier_bytes: 1e9 };
  } catch (e) { out.store = { error: String(e.message || e) }; }
  out.ai_tasks = { total: db.ai.length, pending: db.ai.filter((x) => x.status === 'pending').length,
    note: 'Claude tokens are spent only by the weekly creative task; the engine itself uses no AI tokens' };
  out.db_writes_month = (db.ops || {})[day.slice(0, 7)] || 0;
  return out;
}

async function backup(day) {
  // one copy of the database document per day (one operation), originals never touched
  await copy(DB, `backups/${day}.json`, { access: 'private', addRandomSuffix: false, allowOverwrite: true, contentType: 'application/json' });
  const cutoff = new Date(Date.now() - 30 * 864e5).toISOString().slice(0, 10);
  const r = await list({ prefix: 'backups/', limit: 1000 });
  const old = r.blobs.filter((b) => /^backups\/\d{4}-\d{2}-\d{2}\.json$/.test(b.pathname) && b.pathname.slice(8, 18) < cutoff).map((b) => b.url);
  if (old.length) await del(old);
  return { file: `backups/${day}.json`, kept: r.blobs.length - old.length, pruned: old.length };
}

export default async function handler(req, res) {
  const secret = process.env.CRON_SECRET;
  if (!secret || req.headers.authorization !== `Bearer ${secret}`) return res.status(401).json({ ok: false });
  const today = baghdad();
  const db0 = await loadDB(0);
  const run = db0.run || {}, control = db0.control || {};
  const rec = { wakes: 0, checks: 0, ...((db0.watchdog.days || {})[today] || {}) };
  rec.checks += 1; rec.last_check = nowIso();
  const notes = [];
  const lateHour = new Date().getUTCHours(); // the daily episode is due after 01:00 Baghdad (22:00 UTC)

  // 1. did today's production happen?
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

  // 2 + 3. once a day: usage record and backup
  const out = { ok: true, today, action, hour_utc: lateHour };
  let u = null;
  if (!rec.usage_done) {
    u = await usage(new Date(Date.now() - 864e5).toISOString().slice(0, 10), db0);
    try { out.backup = await backup(today); } catch (e) { out.backup = { error: String(e.message || e) }; }
    u.backup = out.backup;
    rec.usage_done = true;
    if (u.store && u.store.bytes > 0.8e9) notes.push({ level: 'warn', title: 'المخزن قارب حد الخطة المجانية', body: `${(u.store.bytes / 1e9).toFixed(2)} GB من 1 GB` });
    if (u.db_writes_month > 1200) notes.push({ level: 'warn', title: 'عمليات الكتابة في المخزن تقترب من الحد المجاني', body: `${u.db_writes_month} كتابة في قاعدة البيانات هذا الشهر (الحد المجاني لكل العمليات المتقدمة 2000)` });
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
