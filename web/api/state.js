import { isOwner } from '../lib/store.js';
import { fullState } from '../lib/snapshot.js';
export default async function handler(req, res) {
  if (!isOwner(req)) return res.status(401).json({ error: 'login required' });
  res.setHeader('Cache-Control', 'no-store');
  try { res.json(await fullState()); } catch (e) { res.status(500).json({ error: String(e.message || e) }); }
}
