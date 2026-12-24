// 올리기 버튼이 보낸 '잠긴' 자료를 맥이 가져갈 때까지 맡아 둔다. 내용은 여기서 풀 수 없다.
// 자료 추천도 여기서 받아 센다. 누가 눌렀는지는 브라우저가 만든 임의의 번호로만 구분한다.
import { mcp } from './mcp.js';
const MAX = 24 * 1024 * 1024, KEEP = 14 * 86400, FULL = 40;
const enc = new TextEncoder();

// 추천. 한국 시각으로 오늘 0시, 이번 주 월요일 0시, 이번 달 1일 0시부터 센다
const KST = 9 * 3600e3, DAY = 86400e3;
export function since(now) {
  const k = new Date(now + KST), day = Math.floor((now + KST) / DAY);
  return [day * DAY, (day - (day + 3) % 7) * DAY, Date.UTC(k.getUTCFullYear(), k.getUTCMonth(), 1)].map(x => x - KST);
}
// 자료마다 [오늘, 이번 주, 이번 달, 전체]
async function tally(env, item) {
  const { results } = await env.VOTES.prepare(
    `SELECT item, SUM(at >= ?1) d, SUM(at >= ?2) w, SUM(at >= ?3) m, COUNT(*) n FROM votes WHERE live = 1${item ? ' AND item = ?4' : ''} GROUP BY item`
  ).bind(...since(Date.now()), ...(item ? [item] : [])).all();
  return Object.fromEntries(results.map(x => [x.item, [x.d, x.w, x.m, x.n]]));
}
// 공개된 자료에만 추천할 수 있다
async function items(env) {
  const x = await fetch(env.ITEMS, { cf: { cacheTtl: 60, cacheEverything: true } });
  if (!x.ok) throw new Error('items ' + x.status);
  return x.json();
}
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

    // AI 앱은 여러 선생님이 같은 주소로 들어올 수 있어 한도를 넉넉히 따로 둔다
    if (p === '/mcp') {
      const { success } = await env.MCP_LIMIT.limit({ key: q.headers.get('cf-connecting-ip') || 'x' });
      if (!success) return say(429);
      return mcp(q, { site: env.ITEMS.replace(/items\.json$/, ''), origins: env.ORIGINS.split(' '), items: () => items(env), votes: () => tally(env) });
    }
    if (p === '/votes' && q.method === 'GET') return say(200, await tally(env));
    if (p === '/vote' && q.method === 'POST') {
      const { success } = await env.VOTE_LIMIT.limit({ key: q.headers.get('cf-connecting-ip') || 'x' });
      if (!success) return say(429);
      if (!(+q.headers.get('content-length') <= 200)) return say(413);
      const { item, voter, on } = await q.json().catch(() => null) || {};
      if (!/^\d{6}-[0-9a-f]{8}$/.test(item) || !/^[0-9a-f]{32}$/.test(voter) || typeof on !== 'boolean') return say(400);
      try { if (!(await items(env)).some(d => d.id === item)) return say(404); } catch { return say(503); }
      // 취소했다가 다시 눌러도 처음 누른 때를 지킨다. 그래야 순위를 끌어올릴 수 없다
      if (on) await env.VOTES.prepare('INSERT INTO votes (item, voter, at) VALUES (?1, ?2, ?3) ON CONFLICT DO UPDATE SET live = 1').bind(item, voter, Date.now()).run();
      else await env.VOTES.prepare('UPDATE votes SET live = 0 WHERE item = ?1 AND voter = ?2').bind(item, voter).run();
      return say(200, (await tally(env, item))[item] || [0, 0, 0, 0]);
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
