import { isWorker, body, signedPut } from '../../lib/store.js';
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  const b = await body(req);
  if (!/^(projects|live|library)\/[\w\-./]+$/.test(b.pathname || '') || b.pathname.includes('..')) return res.status(400).json({ error: 'bad pathname' });
  res.json({ url: await signedPut(b.pathname, b.content_type || 'application/octet-stream') });
}
