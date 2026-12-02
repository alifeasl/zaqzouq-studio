// Server-Sent Events. One database read per tick: every 8 s while the engine is running, every 45 s otherwise
// (free-tier friendly). EventSource reconnects by itself after ~55 s.
import { isOwner } from '../lib/store.js';
import { liveState } from '../lib/snapshot.js';
export default async function handler(req, res) {
  if (!isOwner(req)) return res.status(401).end();
  res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive', 'X-Accel-Buffering': 'no' });
  let last = '', alive = true;
  req.on('close', () => { alive = false; });
  const end = Date.now() + 54e3;
  while (alive && Date.now() < end) {
    let wait = 45e3;
    try {
      const s = await liveState(0);
      const running = s.run && s.run.status === 'running';
      wait = running ? 8e3 : 45e3;
      const key = JSON.stringify([s.run, s.control, s.requests, s.logs.length, s.logs.at(-1), s.notifications[0]]);
      if (key !== last) { last = key; res.write(`event: live\ndata: ${JSON.stringify(s)}\n\n`); }
      else res.write(`: ping ${Date.now()}\n\n`);
    } catch (e) { res.write(`event: error\ndata: ${JSON.stringify({ error: String(e.message || e) })}\n\n`); }
    const until = Math.min(end, Date.now() + wait);
    while (alive && Date.now() < until) { await new Promise((r) => setTimeout(r, 1000)); }
  }
  res.write('retry: 3000\n\n');
  res.end();
}
