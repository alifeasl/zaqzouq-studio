import { checkPassword, makeSession, body } from '../lib/store.js';
export default async function handler(req, res) {
  if (req.method !== 'POST') return res.status(405).end();
  const b = await body(req);
  if (!checkPassword(b.password)) { await new Promise((r) => setTimeout(r, 800)); return res.status(401).json({ error: 'wrong password' }); }
  res.setHeader('Set-Cookie', `zq_session=${encodeURIComponent(makeSession())}; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=${30 * 86400}`);
  res.json({ ok: true });
}
