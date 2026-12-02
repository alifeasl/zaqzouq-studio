import { isWorker, body } from '../../lib/store.js';
import { list } from '@vercel/blob';
export default async function handler(req, res) {
  if (!(await isWorker(req))) return res.status(401).end();
  const b = await body(req);
  if (!/^(projects|live|library)\/[\w\-./]*$/.test(b.prefix || '')) return res.status(400).json({ error: 'bad prefix' });
  const items = []; let cursor;
  do { const r = await list({ prefix: b.prefix, cursor, limit: 1000 }); items.push(...r.blobs.map((x) => ({ pathname: x.pathname, size: x.size, uploadedAt: x.uploadedAt }))); cursor = r.hasMore ? r.cursor : null; } while (cursor);
  res.json({ items });
}
