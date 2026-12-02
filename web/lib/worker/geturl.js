import { isWorker, body, signedGet } from '../store.js';
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  const b = await body(req);
  if (!/^(projects|live|library)\/[\w\-./]+$/.test(b.pathname || '') || b.pathname.includes('..')) return res.status(400).json({ error: 'bad pathname' });
  try { res.json({ url: await signedGet(b.pathname, 2) }); } catch (e) { if (e.status === 400 || e.status === 404) return res.json({ url: null }); throw e; }
}
