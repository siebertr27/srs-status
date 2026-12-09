export async function onRequestPost({ request, env }) {
  const db = env.STATUS_DB;
  if (!db) return new Response("STATUS_DB binding missing", { status: 500 });
  const cfg = await db.prepare("SELECT value FROM config WHERE key = 'agent_secret'").first();
  const secret = request.headers.get("x-agent-secret") || "";
  if (!cfg || !cfg.value || !secret || secret !== cfg.value) {
    return new Response("unauthorized", { status: 401 });
  }
  let body;
  try { body = await request.json(); } catch { return new Response("bad json", { status: 400 }); }
  const items = Array.isArray(body.hosts) ? body.hosts : [];
  if (!items.length) return new Response("empty report", { status: 400 });
  const now = new Date().toISOString();
  const stmts = [];
  for (const it of items.slice(0, 64)) {
    const name = String(it.name || "").trim().slice(0, 64);
    if (!name) continue;
    const ok = it.ok ? 1 : 0;
    const lat = Number.isFinite(it.latency_ms) ? Math.round(it.latency_ms) : null;
    stmts.push(db.prepare(
      "INSERT INTO status_latest (host, ok, latency_ms, checked_at) VALUES (?, ?, ?, ?) " +
      "ON CONFLICT(host) DO UPDATE SET ok = excluded.ok, latency_ms = excluded.latency_ms, checked_at = excluded.checked_at"
    ).bind(name, ok, lat, now));
    stmts.push(db.prepare(
      "INSERT INTO status_history (host, ok, latency_ms, checked_at) VALUES (?, ?, ?, ?)"
    ).bind(name, ok, lat, now));
  }
  await db.batch(stmts);
  if (Math.random() < 0.02) {
    await db.prepare("DELETE FROM status_history WHERE checked_at < ?")
      .bind(new Date(Date.now() - 30 * 86400 * 1000).toISOString()).run();
  }
  return Response.json({ ok: true, recorded: stmts.length / 2, at: now });
}
