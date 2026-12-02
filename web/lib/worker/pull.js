import { isWorker, loadDB, updateDB, budget, requeueStuck } from '../store.js';
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  let db = await loadDB(0);
  if (requeueStuck(structuredClone(db)) > 0) { await updateDB((d) => { requeueStuck(d); }); db = await loadDB(0); }
  let b = null; try { b = await budget(); } catch (e) { b = { level: 'unknown', error: String(e.message || e).slice(0, 200) }; }
  res.json({ control: db.control, requests: db.requests.filter((x) => x.status === 'pending'), done_slugs: db.done, projects: db.projects,
    run: db.run, seeded: !!db.seeded, budget: b });
}
