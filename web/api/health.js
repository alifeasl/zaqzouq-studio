import { readJSON, P } from '../lib/store.js';
export default async function handler(req, res) {
  const run = await readJSON(P.run, null).catch(() => null);
  res.json({ ok: true, store: true, worker_heartbeat: run ? run.heartbeat_at : null });
}
