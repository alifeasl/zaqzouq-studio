// The page's buttons: every press is stored, and start/rerun actions also wake the worker on GitHub Actions right away.
import { isOwner, body, updateDB, nowIso } from '../lib/store.js';
import crypto from 'node:crypto';
const ACTIONS = ['start', 'pause', 'resume', 'rerender_scene', 'recut', 'remix', 'retry_errors', 'publish_hold', 'publish_release', 'notes_read'];
export default async function handler(req, res) {
  if (!isOwner(req)) return res.status(401).json({ error: 'login required' });
  if (req.method !== 'POST') return res.status(405).end();
  const b = await body(req);
  if (!ACTIONS.includes(b.action)) return res.status(400).json({ error: 'unknown action' });
  if (b.action === 'notes_read') {
    await updateDB((db) => { db.notify.forEach((n) => { n.read = true; }); });
    return res.json({ ok: true });
  }
  const item = { id: crypto.randomUUID(), action: b.action, project: b.project || null, scene: b.scene || null,
    note: (b.note || '').slice(0, 300) || null, at: nowIso(), status: 'pending', result: null };
  await updateDB((db) => {
    const c = db.control;
    if (b.action === 'pause' || b.action === 'resume') c.paused = b.action === 'pause';
    if (b.action === 'publish_hold' || b.action === 'publish_release') c.publish_hold = b.action === 'publish_hold';
    c.updated_at = nowIso(); c.updated_by = 'owner';
    db.requests.push(item); db.requests = db.requests.slice(-200);
  });
  let dispatched = null;
  const needsWorker = ['start', 'resume', 'rerender_scene', 'recut', 'remix', 'retry_errors'].includes(b.action);
  if (needsWorker && process.env.GH_DISPATCH_TOKEN && process.env.GH_REPO) {
    const g = await fetch(`https://api.github.com/repos/${process.env.GH_REPO}/actions/workflows/produce.yml/dispatches`, {
      method: 'POST', headers: { Authorization: `Bearer ${process.env.GH_DISPATCH_TOKEN}`, Accept: 'application/vnd.github+json',
        'User-Agent': 'zaqzouq-control' }, body: JSON.stringify({ ref: 'main', inputs: { reason: b.action } }) });
    dispatched = g.status === 204;
  }
  res.json({ ok: true, item, dispatched });
}
