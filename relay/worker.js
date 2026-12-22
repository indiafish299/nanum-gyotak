// 올리기 버튼이 보낸 '잠긴' 자료를 맥이 가져갈 때까지 맡아 둔다. 내용은 여기서 풀 수 없다.
const MAX = 24 * 1024 * 1024, KEEP = 14 * 86400, FULL = 40;
const enc = new TextEncoder();
async function same(a, b) {
  if (!a || !b) return false;
  const [x, y] = await Promise.all([a, b].map(s => crypto.subtle.digest('SHA-256', enc.encode(s))));
  return crypto.subtle.timingSafeEqual(x, y);
}
export default {
  async fetch(q, env) {
    const { pathname: p } = new URL(q.url), from = q.headers.get('origin') || '';
    const h = { 'cache-control': 'no-store', vary: 'origin' };
    if (env.ORIGINS.split(' ').includes(from)) Object.assign(h, {
      'access-control-allow-origin': from, 'access-control-allow-methods': 'POST',
      'access-control-allow-headers': 'content-type,x-code', 'access-control-max-age': '86400' });
    const say = (s, o = {}) => Response.json(o, { status: s, headers: h });
    if (q.method === 'OPTIONS') return new Response(null, { status: 204, headers: h });

    if (p === '/up' && q.method === 'POST') {
      const { success } = await env.LIMIT.limit({ key: q.headers.get('cf-connecting-ip') || 'x' });
      if (!success) return say(429);
      if (!await same(q.headers.get('x-code'), env.UPLOAD_CODE)) return say(401);
      const n = +q.headers.get('content-length');
      if (!n) return say(411);
      if (n > MAX) return say(413);
      const { keys } = await env.BOX.list({ limit: FULL });
      if (keys.length >= FULL) return say(507);
      const b = await q.arrayBuffer();
      if (b.byteLength < 420 || b.byteLength > MAX) return say(400);
      const id = crypto.randomUUID().replaceAll('-', '').slice(0, 16);
      await env.BOX.put(id, b, { expirationTtl: KEEP });
      return say(202, { id });
    }

    // 아래는 맥만 쓴다
    if (!await same(q.headers.get('authorization'), 'Bearer ' + env.PULL_TOKEN)) return say(404);
    if (p === '/list') return say(200, (await env.BOX.list({ limit: 100 })).keys.map(k => k.name));
    const id = p.match(/^\/f\/([0-9a-f]{16})$/)?.[1];
    if (id && q.method === 'GET') {
      const b = await env.BOX.get(id, 'stream');
      return b ? new Response(b, { headers: h }) : say(404);
    }
    if (id && q.method === 'DELETE') { await env.BOX.delete(id); return say(200); }
    return say(404);
  },
};
