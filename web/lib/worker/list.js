import { isWorker, body, listPrefix } from '../store.js';
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  const b = await body(req);
  if (!/^(projects|live|library)\/[\w\-./]*$/.test(b.prefix || '')) return res.status(400).json({ error: 'bad prefix' });
  res.json({ items: await listPrefix(b.prefix) });
}
