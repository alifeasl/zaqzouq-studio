import { loadDB } from '../lib/store.js';
// Public liveness check: counts and stage names only (no media URLs, no account data). Cached 60 s per instance.
export default async function handler(req, res) {
  const db = await loadDB(60e3);
  const byKind = {};
  for (const m of db.media) byKind[m.kind || 'other'] = (byKind[m.kind || 'other'] || 0) + 1;
  res.json({ ok: true, store: true, worker_heartbeat: db.run.heartbeat_at || null, run_status: db.run.status || null,
    last_success_day: db.run.last_success_day || null, media_count: db.media.length, media_by_kind: byKind,
    projects: Object.entries(db.projects).map(([slug, p]) => ({ slug, stages: p.stages || null, creative: p.creative ? p.creative.score : null, youtube: !!p.youtube_id })),
    watchdog: db.watchdog && db.watchdog.last ? db.watchdog.last : null, db_writes_this_month: (db.ops || {})[new Date().toISOString().slice(0, 7)] || 0 });
}
