// All worker endpoints in one function (the free plan allows 12 functions per deployment).
import pull from '../../lib/worker/pull.js';
import push from '../../lib/worker/push.js';
import presign from '../../lib/worker/presign.js';
import list from '../../lib/worker/list.js';
import geturl from '../../lib/worker/geturl.js';
const OPS = { pull, push, presign, list, geturl };
export default async function handler(req, res) {
  const op = OPS[req.query.op];
  if (!op) return res.status(404).json({ error: 'unknown worker endpoint' });
  return op(req, res);
}
