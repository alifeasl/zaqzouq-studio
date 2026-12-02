import { loadDB, signedGet } from './store.js';
// Everything the page shows comes from the one database document; media get short-lived presigned URLs (signed locally).
export function liveFrom(db) {
  return { run: db.run || null, control: db.control || {}, requests: (db.requests || []).slice(-40).reverse(), logs: (db.recent || []).slice(-400),
    notifications: (db.notify || []).slice(0, 30), watchdog: db.watchdog && db.watchdog.last ? db.watchdog.last : null, server_time: new Date().toISOString() };
}
export async function liveState(maxAgeMs = 0) {
  const db = await loadDB(maxAgeMs);
  const live = liveFrom(db);
  if (live.run && live.run.snapshot_pathname) { try { live.run = { ...live.run, snapshot_url: await signedGet(live.run.snapshot_pathname, 1) }; } catch (e) { /* no snapshot */ } }
  return live;
}
export async function fullState() {
  const db = await loadDB(0);
  const live = liveFrom(db);
  if (live.run && live.run.snapshot_pathname) { try { live.run = { ...live.run, snapshot_url: await signedGet(live.run.snapshot_pathname, 1) }; } catch (e) { /* none */ } }
  const media = await Promise.all((db.media || []).map(async (m) => ({ ...m, url: m.pathname ? await signedGet(m.pathname, 6).catch(() => null) : m.url })));
  const catalog = JSON.parse(JSON.stringify(db.catalog || {}));
  if (catalog.sfx && catalog.sfx.items) catalog.sfx.items = await Promise.all(catalog.sfx.items.map(async (s) => ({ ...s, url: s.pathname ? await signedGet(s.pathname, 6).catch(() => null) : null })));
  return { ...live, media, projects: db.projects || {}, catalog, usage: (db.usage || []).slice(0, 30), ops: db.ops || {}, ai: (db.ai || []).slice(-30).reverse() };
}
