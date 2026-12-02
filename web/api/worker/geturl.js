import { isWorker, body, signedGet } from '../../lib/store.js';
import { head } from '@vercel/blob';
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  const b = await body(req);
  if (!/^(projects|live|library)\/[\w\-./]+$/.test(b.pathname || '') || b.pathname.includes('..')) return res.status(400).json({ error: 'bad pathname' });
  try { await head(b.pathname); } catch (e) { return res.json({ url: null }); }
  res.json({ url: await signedGet(b.pathname, 2) });
}
