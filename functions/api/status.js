export async function onRequestGet({ env }) {
  const db = env.STATUS_DB;
  if (!db) return Response.json({ error: "STATUS_DB binding missing" }, { status: 500 });
  const latest = await db.prepare(
    "SELECT host, ok, latency_ms, checked_at FROM status_latest ORDER BY host"
  ).all();
  const since = new Date(Date.now() - 24 * 3600 * 1000).toISOString();
  const hist = await db.prepare(
    "SELECT host, COUNT(*) AS n, SUM(ok) AS upn FROM status_history WHERE checked_at > ? GROUP BY host"
  ).bind(since).all();
  const up = {};
  for (const r of hist.results || []) {
    up[r.host] = r.n ? Math.round((1000 * r.upn) / r.n) / 10 : null;
  }
  const hosts = {};
  for (const r of latest.results || []) {
    hosts[r.host] = {
      ok: !!r.ok,
      latency_ms: r.latency_ms,
      checked_at: r.checked_at,
      uptime24: up[r.host] === undefined ? null : up[r.host],
    };
  }
  return Response.json({ generated_at: new Date().toISOString(), hosts });
}
