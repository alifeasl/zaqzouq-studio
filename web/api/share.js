// Short-lived download link for ONE private file, for handing a finished episode to an uploader (e.g. the owner's
// YouTube connection). The request must carry an HMAC of path+expiry made with the server's cron secret, so the secret
// itself never travels; the link it returns works for at most 2 hours.
import crypto from 'node:crypto';
import { signedGet } from '../lib/store.js';
export default async function handler(req, res) {
  const { path, exp, sig } = req.query || {};
  const secret = process.env.CRON_SECRET || '';
  if (!secret || !path || !exp || !sig) return res.status(400).json({ error: 'path, exp and sig required' });
  if (!/^projects\/[\w-]+\/[\w.-]+$/.test(path)) return res.status(400).json({ error: 'bad path' });
  const e = Number(exp);
  if (!(e > Date.now() / 1000) || e > Date.now() / 1000 + 3 * 3600) return res.status(403).json({ error: 'expired or too far' });
  const want = crypto.createHmac('sha256', secret).update(`${path}\n${exp}`).digest('hex');
  if (want.length !== String(sig).length || !crypto.timingSafeEqual(Buffer.from(want), Buffer.from(String(sig)))) return res.status(403).json({ error: 'bad signature' });
  try { res.json({ url: await signedGet(path, 2), expires_in_s: 7200 }); } catch (err) { res.status(404).json({ error: 'not found' }); }
}
