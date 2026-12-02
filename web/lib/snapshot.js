import { loadDB, loadLive, signedGet, signMany, budget } from './store.js';
// Everything the page shows comes from the one database document; media get short-lived signed URLs (one batch request).
export function liveFrom(db) {
  return { run: db.run || null, control: db.control || {}, requests: (db.requests || []).slice(-40).reverse(), logs: (db.recent || []).slice(-400),
    notifications: (db.notify || []).slice(0, 30), watchdog: db.watchdog && db.watchdog.last ? db.watchdog.last : null, server_time: new Date().toISOString() };
}
async function withSnapshot(live) {
  if (live.run && live.run.snapshot_pathname) { try { live.run = { ...live.run, snapshot_url: await signedGet(live.run.snapshot_pathname, 1) }; } catch (e) { /* no snapshot */ } }
  return live;
}
export async function liveState() { return withSnapshot(liveFrom(await loadLive())); }
export async function fullState() {
  const db = await loadDB(0);
  const live = await withSnapshot(liveFrom(db));
  const catalog = JSON.parse(JSON.stringify(db.catalog || {}));
  const sfx = (catalog.sfx && catalog.sfx.items) || [];
  const urls = await signMany([...new Set([...(db.media || []).map((m) => m.pathname), ...sfx.map((s) => s.pathname)].filter(Boolean))], 6).catch(() => ({}));
  const media = (db.media || []).map((m) => ({ ...m, url: m.pathname ? urls[m.pathname] || null : m.url }));
  sfx.forEach((s) => { s.url = s.pathname ? urls[s.pathname] || null : null; });
  let b = null; try { b = await budget(); } catch (e) { b = { level: 'unknown' }; }
  return { ...live, budget: b, media, projects: db.projects || {}, catalog, usage: (db.usage || []).slice(0, 30), ops: db.ops || {}, ai: (db.ai || []).slice(-30).reverse() };
}
