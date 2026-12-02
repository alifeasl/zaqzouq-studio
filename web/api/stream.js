// Server-Sent Events: pushes the live part of the state when it changes (runs up to ~55 s; EventSource reconnects by itself).
import { isOwner } from '../lib/store.js';
import { liveState } from '../lib/snapshot.js';
export default async function handler(req, res) {
  if (!isOwner(req)) return res.status(401).end();
  res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-store', Connection: 'keep-alive', 'X-Accel-Buffering': 'no' });
  let last = '', alive = true;
  req.on('close', () => { alive = false; });
  const end = Date.now() + 52e3;
  while (alive && Date.now() < end) {
    try {
      const s = await liveState();
      const key = JSON.stringify([s.run, s.control, s.requests, s.logs.length, s.logs.at(-1)]);
      if (key !== last) { last = key; res.write(`event: live\ndata: ${JSON.stringify(s)}\n\n`); }
      else res.write(`: ping ${Date.now()}\n\n`);
    } catch (e) { res.write(`event: error\ndata: ${JSON.stringify({ error: String(e.message || e) })}\n\n`); }
    await new Promise((r) => setTimeout(r, 4000));
  }
  res.write('retry: 2000\n\n');
  res.end();
}
