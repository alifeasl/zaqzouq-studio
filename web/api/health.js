import { readJSON, P } from '../lib/store.js';
// Public liveness check. Counts and stage names only: no media URLs, no titles beyond the episode slug, no account data.
export default async function handler(req, res) {
  const [run, media, projects] = await Promise.all([
    readJSON(P.run, null).catch(() => null),
    readJSON(P.media, { items: [] }).catch(() => ({ items: [] })),
    readJSON(P.projects, {}).catch(() => ({})),
  ]);
  const list = Array.isArray(media) ? media : (media && Array.isArray(media.items) ? media.items : []);
  const byKind = {};
  for (const m of list) byKind[m.kind || 'other'] = (byKind[m.kind || 'other'] || 0) + 1;
  const proj = Object.entries(projects || {}).map(([slug, p]) => ({ slug, status: p && p.status, stage: p && p.stage, files: p && p.files ? Object.keys(p.files).length : undefined }));
  res.json({
    ok: true, store: true,
    worker_heartbeat: run ? run.heartbeat_at : null,
    run_status: run ? run.status : null,
    last_success_day: run ? run.last_success_day : null,
    media_count: list.length, media_by_kind: byKind,
    project_media: list.filter((m) => String(m.id || '').includes(':')).length,
    projects: proj.slice(0, 20),
  });
}
