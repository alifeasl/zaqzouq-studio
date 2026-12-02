export default function handler(req, res) {
  res.setHeader('Set-Cookie', 'zq_session=; Path=/; HttpOnly; Secure; SameSite=Strict; Max-Age=0');
  res.json({ ok: true });
}
