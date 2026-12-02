import { readJSON, signedGet, P, CATALOGS } from './store.js';
// Everything the page shows, from the store; media get short-lived signed URLs.
export async function liveState() {
  const day = new Date().toISOString().slice(0, 10);
  const yday = new Date(Date.now() - 864e5).toISOString().slice(0, 10);
  const [run, control, requests, logA, logB] = await Promise.all([
    readJSON(P.run, null), readJSON(P.control, {}), readJSON(P.requests, { items: [] }),
    readJSON(P.logs(day), { items: [] }), readJSON(P.logs(yday), { items: [] })]);
  if (run && run.snapshot_pathname) { try { run.snapshot_url = await signedGet(run.snapshot_pathname, 1); } catch (e) { run.snapshot_url = null; } }
  return { run, control, requests: requests.items.slice(-40).reverse(), logs: [...logB.items, ...logA.items].slice(-500), server_time: new Date().toISOString() };
}
export async function fullState() {
  const live = await liveState();
  const [media, projects, ...cats] = await Promise.all([readJSON(P.media, { items: [] }), readJSON(P.projects, {}),
    ...CATALOGS.map((c) => readJSON(P.catalog(c), null))]);
  const catalog = {};
  CATALOGS.forEach((c, i) => { if (cats[i]) catalog[c] = cats[i]; });
  const items = await Promise.all(media.items.map(async (m) => ({ ...m, url: m.pathname ? await signedGet(m.pathname, 6).catch(() => null) : m.url })));
  if (catalog.sfx && catalog.sfx.items) catalog.sfx.items = await Promise.all(catalog.sfx.items.map(async (s) => ({ ...s, url: s.pathname ? await signedGet(s.pathname, 6).catch(() => null) : null })));
  return { ...live, media: items, projects, catalog };
}
