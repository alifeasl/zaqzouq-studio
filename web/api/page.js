// The control-room page is served from the repository (main branch), so page updates ship with a git push and need no
// redeploy. The same repository already holds the engine code, so it carries the same trust. Cached 2 min per instance.
let html = null, at = 0;
export default async function handler(req, res) {
  if (!html || Date.now() - at > 120e3) {
    try {
      const r = await fetch(`https://raw.githubusercontent.com/${process.env.GH_REPO}/main/web/public/control.html`, { headers: { 'User-Agent': 'zaqzouq-control' } });
      if (r.ok) { const t = await r.text(); if (t.startsWith('<!DOCTYPE html>')) { html = t; at = Date.now(); } }
    } catch (e) { /* keep the last good copy */ }
  }
  if (!html) return res.redirect(302, '/control.html');
  res.setHeader('Content-Type', 'text/html; charset=utf-8');
  res.setHeader('Cache-Control', 'no-store');
  res.setHeader('Content-Security-Policy', "default-src 'self'; img-src 'self' https: data:; media-src 'self' https:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'");
  res.send(html);
}
