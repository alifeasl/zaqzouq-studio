import { isWorker, readJSON, P } from '../../lib/store.js';
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  const [control, r, done, projects, run, seeded] = await Promise.all([readJSON(P.control, {}), readJSON(P.requests, { items: [] }),
    readJSON(P.done, { slugs: [] }), readJSON(P.projects, {}), readJSON(P.run, {}), readJSON('state/seeded.json', null)]);
  res.json({ control, requests: r.items.filter((x) => x.status === 'pending'), done_slugs: done.slugs, projects, run, seeded: !!seeded });
}
