// The page's buttons: every press is stored, and start/rerun actions also wake the worker on GitHub Actions right away.
import { isOwner, body, updateDB, nowIso, insertRows, backupDB } from '../lib/store.js';
import crypto from 'node:crypto';
const ACTIONS = ['start', 'pause', 'resume', 'new_project', 'rerender_scene', 'reanimate', 'recut', 'remix', 'rerender', 'retry_errors', 'reschedule', 'publish_hold', 'publish_release', 'backup_now', 'notes_read'];
export default async function handler(req, res) {
  if (!isOwner(req)) return res.status(401).json({ error: 'login required' });
  if (req.method !== 'POST') return res.status(405).end();
  const b = await body(req);
  if (!ACTIONS.includes(b.action)) return res.status(400).json({ error: 'unknown action' });
  if (b.action === 'backup_now') {
    const day = new Date(Date.now() + 3 * 3600e3).toISOString().slice(0, 10);
    const r = await backupDB(day);
    await updateDB((db) => { db.requests.push({ id: crypto.randomUUID(), action: 'backup_now', at: nowIso(), status: 'done', result: `نسخة احتياطية: ${r.key}` }); });
    return res.json({ ok: true, done: r });
  }
  if (b.action === 'reschedule') {
    const when = Date.parse(b.when || '');
    if (!b.project || isNaN(when) || when < Date.now()) return res.status(400).json({ error: 'اختر الحلقة وموعداً في المستقبل' });
    const iso = new Date(when).toISOString();
    await updateDB((db) => { if (db.projects[b.project]) db.projects[b.project].scheduled_at = iso; db.requests.push({ id: crypto.randomUUID(), action: 'reschedule', project: b.project, at: nowIso(), status: 'done', result: `الموعد الجديد ${iso}` }); });
    try { await insertRows('zq_publish_queue', [{ project_id: b.project, scheduled_at: iso, updated_at: nowIso() }], 'project_id'); } catch (e) { /* queue row created when the project exists in the table */ }
    return res.json({ ok: true, scheduled_at: iso });
  }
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
  // the durable task queue (history of every command and its result)
  try { await insertRows('zq_tasks', [{ id: item.id, action: item.action, project_id: item.project, scene: item.scene, note: item.note, status: 'pending' }]); } catch (e) { /* document copy already saved */ }
  let dispatched = null;
  const needsWorker = ['start', 'resume', 'new_project', 'rerender_scene', 'reanimate', 'recut', 'remix', 'rerender', 'retry_errors'].includes(b.action);
  if (needsWorker && process.env.GH_DISPATCH_TOKEN && process.env.GH_REPO) {
    const g = await fetch(`https://api.github.com/repos/${process.env.GH_REPO}/actions/workflows/produce.yml/dispatches`, {
      method: 'POST', headers: { Authorization: `Bearer ${process.env.GH_DISPATCH_TOKEN}`, Accept: 'application/vnd.github+json',
        'User-Agent': 'zaqzouq-control' }, body: JSON.stringify({ ref: 'main', inputs: { reason: b.action } }) });
    dispatched = g.status === 204;
  }
  res.json({ ok: true, item, dispatched });
}
