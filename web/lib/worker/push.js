// Worker -> control room. One write to the live document, then the same facts into the central tables
// (events, assets, projects, tasks, runs, errors). A table write failing never loses the document write.
import { isWorker, body, updateDB, readJSON, writeJSON, P, nowIso, note, insertRows, patchRows } from '../store.js';
const S = (x, n) => (x == null ? null : String(x).slice(0, n));
async function mirror(b) {
  const jobs = [];
  if (b.events && b.events.length) {
    jobs.push(insertRows('zq_events', b.events.slice(0, 500).map((e) => ({ at: e.at, run_id: S(e.run_id, 64), agent: S(e.agent, 80), kind: S(e.kind, 20),
      stage: S(e.stage, 40), msg: S(e.msg, 2000), tool: S(e.tool, 200), detail: S(e.detail, 2000) }))));
    const errs = b.events.filter((e) => e.kind === 'error');
    if (errs.length) jobs.push(insertRows('zq_errors', errs.map((e) => ({ at: e.at, run_id: S(e.run_id, 64), stage: S(e.stage, 40), error: S(e.msg + (e.detail ? ` — ${e.detail}` : ''), 3000) }))));
  }
  if (b.projects) jobs.push(insertRows('zq_projects', Object.entries(b.projects).map(([id, p]) => ({ id, title_ar: p.title_ar || null, title_en: p.title_en || null,
    status: p.status || (p.stages && p.stages.store === 'done' ? 'ready' : 'producing'), stages: p.stages || {}, creative: p.creative || null, qc: p.qc || null,
    youtube_id: p.youtube_id || null, updated_at: nowIso() })), 'id'));
  if (b.media && b.media.length) jobs.push(insertRows('zq_assets', b.media.filter((m) => m.pathname).map((m) => ({ path: m.pathname, project_id: m.slug || null,
    kind: m.kind || 'file', role: m.role || null, sha256: m.sha256 || null, bytes: m.size || null, mime: m.mime || null, label: S(m.label, 300),
    license: m.license || null, source: m.source || null, updated_at: nowIso() })), 'path'));
  if (b.requests) for (const u of b.requests) jobs.push(patchRows('zq_tasks', `id=eq.${encodeURIComponent(u.id)}`, { status: u.status, result: S(u.result, 1000), updated_at: nowIso() }));
  if (b.run && b.run.run_id) jobs.push(insertRows('zq_runs', [{ run_id: b.run.run_id, status: b.run.status || null, trigger: b.run.trigger || null,
    project_id: b.run.project || null, started_at: b.run.started_at || null, finished_at: b.run.finished_at || null, github_run_id: b.run.github_run_id || null }], 'run_id'));
  const res = await Promise.allSettled(jobs);
  return res.filter((r) => r.status === 'rejected').map((r) => String(r.reason && r.reason.message).slice(0, 200));
}
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  const b = await body(req);
  await updateDB((db) => {
    if (b.run) db.run = { ...db.run, ...b.run, heartbeat_at: nowIso() };
    if (b.events && b.events.length) { db.recent.push(...b.events.slice(0, 500)); db.recent = db.recent.slice(-250); }
    if (b.requests) for (const u of b.requests) { const it = db.requests.find((x) => x.id === u.id); if (it) Object.assign(it, { status: u.status, result: u.result, updated_at: nowIso() }); }
    if (b.media) for (const m of b.media) { const i = db.media.findIndex((x) => x.id === m.id); if (i >= 0) db.media[i] = m; else db.media.push(m); }
    if (b.projects) for (const [k, v] of Object.entries(b.projects)) db.projects[k] = { ...(db.projects[k] || {}), ...v };
    if (b.catalog) Object.assign(db.catalog, b.catalog);
    if (b.videos && b.videos.length) { const cur = (db.catalog.videos && db.catalog.videos.items) || []; db.catalog.videos = { items: [...b.videos, ...cur.filter((x) => !b.videos.some((v) => v.title === x.title))] }; }
    if (b.done_slugs && b.done_slugs.length) db.done = [...new Set([...db.done, ...b.done_slugs])];
    if (b.ai_tasks && b.ai_tasks.length) { db.ai.push(...b.ai_tasks); db.ai = db.ai.slice(-300); }
    if (b.seeded) db.seeded = nowIso();
    if (b.logs_seed && b.logs_seed.length) db.recent = [...b.logs_seed, ...db.recent].slice(-250);
    if (b.notify && b.notify.length) b.notify.slice(0, 10).forEach((n) => note(db, n));
  });
  const mirrorErrors = await mirror(b);
  if (b.archive && b.archive.length) {
    const k = P.logs(new Date().toISOString().slice(0, 10));
    const cur = await readJSON(k, { items: [] });
    cur.items.push(...b.archive.slice(0, 3000)); cur.items = cur.items.slice(-6000);
    await writeJSON(k, cur);
  }
  res.json({ ok: true, mirror_errors: mirrorErrors });
}
