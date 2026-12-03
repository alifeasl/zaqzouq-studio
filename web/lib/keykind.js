// Which kind of Supabase key is installed — never the key itself. The server needs a secret / service_role key.
export function keyKind() {
  const k = process.env.SUPABASE_SERVICE_KEY || '';
  if (!k) return 'missing';
  if (k !== k.trim()) return 'has spaces or a line break around it (re-paste it)';
  if (k.startsWith('sb_secret_')) return 'secret';
  if (k.startsWith('sb_publishable_')) return 'publishable (wrong key: public, no server rights)';
  const parts = k.split('.');
  if (parts.length === 3) {
    try { const c = JSON.parse(Buffer.from(parts[1], 'base64url').toString()); return `jwt role=${c.role}${c.role === 'service_role' ? '' : ' (wrong key: needs service_role)'}`; }
    catch (e) { return 'jwt (unreadable)'; }
  }
  return `unknown format (length ${k.length})`;
}
