// Worker -> control room. Merges run state, appends events, updates requests, media, catalogs, projects.
import { isWorker, body, readJSON, writeJSON, P, nowIso } from '../../lib/store.js';
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  const b = await body(req);
  const jobs = [];
  if (b.run) jobs.push((async () => { const cur = await readJSON(P.run, {}); await writeJSON(P.run, { ...cur, ...b.run, heartbeat_at: nowIso() }); })());
  if (b.events && b.events.length) jobs.push((async () => {
    const day = new Date().toISOString().slice(0, 10);
    const cur = await readJSON(P.logs(day), { items: [] });
    cur.items.push(...b.events.slice(0, 500)); cur.items = cur.items.slice(-2000);
    await writeJSON(P.logs(day), cur);
  })());
  if (b.requests && b.requests.length) jobs.push((async () => {
    const cur = await readJSON(P.requests, { items: [] });
    for (const u of b.requests) { const it = cur.items.find((x) => x.id === u.id); if (it) Object.assign(it, { status: u.status, result: u.result, updated_at: nowIso() }); }
    await writeJSON(P.requests, cur);
  })());
  if (b.media && b.media.length) jobs.push((async () => {
    const cur = await readJSON(P.media, { items: [] });
    for (const m of b.media) { const i = cur.items.findIndex((x) => x.id === m.id); if (i >= 0) cur.items[i] = m; else cur.items.push(m); }
    await writeJSON(P.media, cur);
  })());
  if (b.projects) jobs.push((async () => { const cur = await readJSON(P.projects, {}); await writeJSON(P.projects, { ...cur, ...b.projects }); })());
  if (b.catalog) for (const [k, v] of Object.entries(b.catalog)) jobs.push(writeJSON(P.catalog(k), v));
  if (b.videos && b.videos.length) jobs.push((async () => {
    const cur = await readJSON(P.catalog('videos'), { items: [] });
    cur.items = [...b.videos, ...cur.items.filter((x) => !b.videos.some((v) => v.title === x.title))];
    await writeJSON(P.catalog('videos'), cur);
  })());
  if (b.done_slugs && b.done_slugs.length) jobs.push((async () => { const cur = await readJSON(P.done, { slugs: [] }); cur.slugs = [...new Set([...cur.slugs, ...b.done_slugs])]; await writeJSON(P.done, cur); })());
  if (b.ai_tasks && b.ai_tasks.length) jobs.push((async () => { const cur = await readJSON(P.ai, { items: [] }); cur.items.push(...b.ai_tasks); await writeJSON(P.ai, cur); })());
  if (b.seeded) jobs.push(writeJSON('state/seeded.json', { at: nowIso() }));
  if (b.logs_seed && b.logs_seed.length) jobs.push((async () => { const k = P.logs(b.logs_day || new Date().toISOString().slice(0, 10)); const cur = await readJSON(k, { items: [] }); cur.items.unshift(...b.logs_seed); await writeJSON(k, cur); })());
  await Promise.all(jobs);
  res.json({ ok: true });
}
