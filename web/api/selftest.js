// Acceptance self-test against the REAL store (owner login or the cron secret). Every check runs for real and reports
// pass/fail with its measurement; nothing is assumed. Test files live under library/selftest/ and test rows under 'selftest:'.
import crypto from 'node:crypto';
import { isOwner, isWorker, configured, kvGet, writeJSON, updateKey, insertRows, sb, signedPut, signMany, storageUsage, budget, requeueStuck, addNotes, nowIso } from '../lib/store.js';
const sha = (buf) => crypto.createHash('sha256').update(buf).digest('hex');
export default async function handler(req, res) {
  const cron = process.env.CRON_SECRET && req.headers.authorization === `Bearer ${process.env.CRON_SECRET}`;
  if (!isOwner(req) && !cron && !(await isWorker(req))) return res.status(401).json({ error: 'login required' });
  const out = { at: nowIso(), checks: [] };
  const check = async (name, fn) => {
    const t0 = Date.now();
    try { const detail = await fn(); out.checks.push({ name, ok: true, ms: Date.now() - t0, detail }); }
    catch (e) { out.checks.push({ name, ok: false, ms: Date.now() - t0, detail: String(e.message || e).slice(0, 300) }); }
  };
  await check('configured', async () => { if (!configured()) throw new Error('SUPABASE_URL / SUPABASE_SERVICE_KEY missing in Vercel'); return 'yes'; });
  const key = `selftest:${Date.now()}`;
  await check('db write + read', async () => {
    await writeJSON(key, { hello: 'زقزوق', n: 1 });
    const r = await kvGet(key); if (!r || r.value.hello !== 'زقزوق') throw new Error('read-back mismatch'); return 'row written and read back';
  });
  await check('db update (optimistic)', async () => {
    const r = await updateKey(key, (v) => { v.n += 1; }); if (r.value.n !== 2) throw new Error(`n=${r.value.n}`); return `rev ${r.rev}`;
  });
  await check('concurrency (8 parallel updates, none lost)', async () => {
    await Promise.all(Array.from({ length: 8 }, () => updateKey(key, (v) => { v.n += 1; })));
    const r = await kvGet(key); if (r.value.n !== 10) throw new Error(`expected 10, got ${r.value.n}`); return 'n=10';
  });
  await check('tables (events insert + read)', async () => {
    await insertRows('zq_events', [{ run_id: key, agent: 'selftest', kind: 'test', msg: 'self-test row' }]);
    const rows = await sb(`/rest/v1/zq_events?run_id=eq.${encodeURIComponent(key)}&select=id`); if (rows.length !== 1) throw new Error(`${rows.length} rows`);
    await sb(`/rest/v1/zq_events?run_id=eq.${encodeURIComponent(key)}`, { method: 'DELETE', headers: { Prefer: 'return=minimal' } });
    return 'insert/select ok';
  });
  for (const [f, ct] of [['test.mp4', 'video/mp4'], ['test.m4a', 'audio/mp4'], ['test.png', 'image/png']]) {
    await check(`storage upload + playback URL: ${f}`, async () => {
      const src = await fetch(`https://raw.githubusercontent.com/${process.env.GH_REPO}/main/web/selftest/${f}`);
      if (!src.ok) throw new Error(`test file fetch ${src.status}`);
      const buf = Buffer.from(await src.arrayBuffer());
      const path = `library/selftest/${f}`;
      const up = await fetch(await signedPut(path), { method: 'PUT', headers: { 'Content-Type': ct, 'x-upsert': 'true' }, body: buf });
      if (!up.ok) throw new Error(`upload ${up.status} ${(await up.text()).slice(0, 150)}`);
      const url = (await signMany([path], 0.2))[path]; if (!url) throw new Error('no signed URL');
      const g = await fetch(url, { headers: { Range: 'bytes=0-' } });
      const back = Buffer.from(await g.arrayBuffer());
      if (sha(back) !== sha(buf)) throw new Error('downloaded bytes differ');
      return `${buf.length} B, sha256 match, served as ${g.headers.get('content-type')}, range ${g.status === 206 ? 'yes' : 'no'}`;
    });
  }
  await check('stuck task requeue', async () => {
    const old = new Date(Date.now() - 3 * 3600e3).toISOString();
    const d = { run: { status: 'failed', heartbeat_at: old }, requests: [{ id: 'x', status: 'accepted', at: old }] };
    if (requeueStuck(d) !== 1 || d.requests[0].status !== 'pending') throw new Error('not requeued'); return 'accepted task of a dead worker returned to pending';
  });
  await check('resource readings', async () => { const u = await storageUsage(); const b = await budget(0); return `files ${u.files}, ${(u.bytes / 1e6).toFixed(1)} MB, db ${(u.db_bytes / 1e6).toFixed(1)} MB, level ${b.level}`; });
  await sb(`/rest/v1/zq_kv?key=like.selftest:*&key=neq.selftest:last`, { method: 'DELETE', headers: { Prefer: 'return=minimal' } }).catch(() => {});
  out.ok = out.checks.every((c) => c.ok);
  try { await writeJSON('selftest:last', out); await addNotes([{ level: out.ok ? 'ok' : 'bad', title: out.ok ? 'الاختبار الذاتي: كل الفحوص نجحت' : 'الاختبار الذاتي: فشل فحص', body: out.checks.filter((c) => !c.ok).map((c) => c.name).join('، ') }]); } catch (e) { /* report still returned */ }
  res.json(out);
}
