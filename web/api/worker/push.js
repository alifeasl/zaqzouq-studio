// Worker -> control room. Everything in one database write. A run's full event log is archived to logs/DAY.json once, at its end.
import { isWorker, body, updateDB, readJSON, writeJSON, P, nowIso, note } from '../../lib/store.js';
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  const b = await body(req);
  await updateDB((db) => {
    if (b.run) db.run = { ...db.run, ...b.run, heartbeat_at: nowIso() };
    if (b.events && b.events.length) { db.recent.push(...b.events.slice(0, 500)); db.recent = db.recent.slice(-400); }
    if (b.requests) for (const u of b.requests) { const it = db.requests.find((x) => x.id === u.id); if (it) Object.assign(it, { status: u.status, result: u.result, updated_at: nowIso() }); }
    if (b.media) for (const m of b.media) { const i = db.media.findIndex((x) => x.id === m.id); if (i >= 0) db.media[i] = m; else db.media.push(m); }
    if (b.projects) for (const [k, v] of Object.entries(b.projects)) db.projects[k] = { ...(db.projects[k] || {}), ...v };
    if (b.catalog) Object.assign(db.catalog, b.catalog);
    if (b.videos && b.videos.length) { const cur = (db.catalog.videos && db.catalog.videos.items) || []; db.catalog.videos = { items: [...b.videos, ...cur.filter((x) => !b.videos.some((v) => v.title === x.title))] }; }
    if (b.done_slugs && b.done_slugs.length) db.done = [...new Set([...db.done, ...b.done_slugs])];
    if (b.ai_tasks && b.ai_tasks.length) { db.ai.push(...b.ai_tasks); db.ai = db.ai.slice(-300); }
    if (b.seeded) db.seeded = nowIso();
    if (b.logs_seed && b.logs_seed.length) db.recent = [...b.logs_seed, ...db.recent].slice(-400);
    if (b.notify && b.notify.length) b.notify.slice(0, 10).forEach((n) => note(db, n));
  });
  if (b.archive && b.archive.length) {
    const k = P.logs(new Date().toISOString().slice(0, 10));
    const cur = await readJSON(k, { items: [] });
    cur.items.push(...b.archive.slice(0, 3000)); cur.items = cur.items.slice(-6000);
    await writeJSON(k, cur);
  }
  res.json({ ok: true });
}
