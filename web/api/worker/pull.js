import { isWorker, loadDB } from '../../lib/store.js';
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  const db = await loadDB(0);
  res.json({ control: db.control, requests: db.requests.filter((x) => x.status === 'pending'), done_slugs: db.done, projects: db.projects,
    run: db.run, seeded: !!db.seeded });
}
