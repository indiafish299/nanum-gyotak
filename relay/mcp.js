// 클로드 같은 AI 앱이 나눔교탁을 쓰는 창구(MCP). 공개된 자료를 읽기만 한다.
// 올리기는 내용을 채운 주소만 만들어 주고, 보내는 것은 선생님이 사이트에서 직접 한다.
// 요청마다 버전을 적는 새 규격(2026-07-28)과 initialize로 시작하는 예전 규격을 함께 받는다.
const NEW = '2026-07-28', OLD = ['2025-11-25', '2025-06-18', '2025-03-26'], V = 'io.modelcontextprotocol/';
const INFO = { name: 'nanum-gyotak', title: '나눔교탁', version: '1.0.0' };
const GUIDE = '나눔교탁은 선생님들이 만든 수업 도구와 자료(웹앱, 프로그램, 코딩 자료, PPT, 문서)를 나누는 갤러리다. 자료를 권할 때는 도구 결과에 있는 이름과 주소만 쓰고 사용 조건을 함께 알린다. 자료를 올리고 싶다는 선생님에게는 prepare_upload로 만든 주소를 준다. 학생 이름, 연락처, 성적 같은 개인정보는 어떤 칸에도 넣지 않고, 올리기 암호는 묻지 않는다.';
const USES = ['수업 진행', '퀴즈와 평가', '학급 운영', '생기부와 기록', '행정과 문서', '코딩과 AI'];
const KINDS = ['웹앱', '프로그램', '코딩 자료', 'PPT', '문서와 시트'];
const LEVELS = ['초등', '중등', '고등'], PERIOD = { today: ['오늘', 0], week: ['이번 주', 1], month: ['이번 달', 2] };
const SAME = [['ppt', '피피티', '파워포인트', '슬라이드'], ['생기부', '학생부', '생활기록부', '세특'], ['자리', '좌석'], ['뽑기', '추첨', '랜덤'], ['시험', '지필', '평가'], ['ai', '인공지능'], ['파이썬', 'python'], ['엑셀', '시트', '스프레드시트'], ['퀴즈', '게임'], ['코딩', '프로그래밍']];

const str = (description, o = {}) => ({ type: 'string', description, ...o });
const tool = (name, title, description, properties, required = []) => ({
  name, title, description, inputSchema: { type: 'object', properties, required, additionalProperties: false },
  annotations: { title, readOnlyHint: true, destructiveHint: false, openWorldHint: false },
});
const TOOLS = [
  tool('search_materials', '자료 찾기', '선생님들이 올린 자료를 찾는다. 검색어 없이 부르면 조건에 맞는 자료를 모두 훑는다.', {
    query: str('찾는 말. 짧은 낱말 한두 개가 좋다. 예: 자리 바꾸기', { maxLength: 100 }),
    use: str('용도', { enum: USES }), kind: str('자료 종류', { enum: KINDS }),
    level: str('학교급. 모든 학교급용 자료도 함께 나온다', { enum: LEVELS }),
    sort: str('검색어가 없을 때의 순서. new는 새로 올라온 순, recommended는 추천 많은 순', { enum: ['new', 'recommended'] }),
  }),
  tool('trending_materials', '추천 순위', '선생님들이 많이 추천한 자료를 순위대로 보여 준다.', {
    period: str('기간(한국 시각). today는 오늘, week는 월요일부터, month는 1일부터', { enum: Object.keys(PERIOD) }),
  }),
  tool('get_material', '자료 자세히 보기', '자료 하나의 설명, 필요한 것, 사용 조건, 받는 주소를 보여 준다.', { id: str('찾기나 순위 결과에 나온 자료 번호') }, ['id']),
  tool('prepare_upload', '올리기 준비', '올리기 양식을 미리 채운 주소를 만든다. 자료가 올라가지는 않는다. 선생님이 주소를 열어 내용을 확인하고, 파일이 있으면 고르고, 올리기 암호를 적어 직접 보낸다.', {
    title: str('자료 이름', { maxLength: 40 }), description: str('무엇을 해 주는 자료인지 한두 문장', { maxLength: 160 }),
    link: str('깃허브 저장소나 웹앱의 https 주소. 파일로 올릴 자료면 비운다', { maxLength: 300 }),
    use: str('용도', { enum: USES }), kind: str('자료 종류', { enum: KINDS }), level: str('학교급', { enum: ['모두', ...LEVELS] }),
    author: str('만든 사람. 별명도 괜찮다', { maxLength: 20 }), tags: str('검색어. 쉼표로 나눈다', { maxLength: 80 }),
  }, ['title', 'description']),
];

const low = s => String(s ?? '').normalize('NFC').toLowerCase().replace(/\s+/g, '');
function match(d, q) {
  return q.split(/[\s,]+/).filter(Boolean).map(low).reduce((sum, w) => sum + Math.max(0, ...(SAME.find(g => g.includes(w)) || [w]).map(a =>
    (low(d.title).includes(a) ? 10 : low(d.tags + d.kind + USES[d.use]).includes(a) ? 5 : low(d.desc + d.by).includes(a) ? 2 : 0) * (a === w ? 1 : .6))), 0);
}
// 괄호는 encodeURIComponent가 남겨 두는데, 글 속 주소가 거기서 끊길 수 있다
const esc = c => /[!'()*]/.test(c) ? '%' + c.charCodeAt(0).toString(16) : encodeURIComponent(c);
class Bad extends Error {}
function check(t, a) {
  const p = t.inputSchema.properties;
  for (const k of t.inputSchema.required) if (!a[k]) throw new Bad(`${k} 값이 필요합니다.`);
  for (const [k, v] of Object.entries(a)) {
    if (!p[k]) throw new Bad(`${k}: 없는 항목입니다.`);
    if (typeof v !== 'string') throw new Bad(`${k}: 글자로 적어 주세요.`);
    if (p[k].enum && !p[k].enum.includes(v)) throw new Bad(`${k}: ${p[k].enum.join(', ')} 중에서 골라 주세요.`);
    if (v.length > (p[k].maxLength || 60)) throw new Bad(`${k}: ${p[k].maxLength || 60}자까지 적을 수 있습니다.`);
  }
}

async function run(name, a, { site, items, votes }) {
  const page = d => `${site}#m=${d.id}`, got = (d, k) => votes()[d.id]?.[k] || 0;
  const line = (d, n) => `- ${d.title} (${d.kind}, ${USES[d.use]}, ${d.level === '모두' ? '모든 학교급' : d.level})${n ? `, 추천 ${n}` : ''}\n  ${d.desc}\n  만든 사람: ${d.by} / 번호: ${d.id} / 보기: ${page(d)}`;
  if (name === 'prepare_upload') {
    if (a.link) { let u; try { u = new URL(a.link); } catch {} if (u?.protocol !== 'https:') throw new Bad('link: https://로 시작하는 주소를 적어 주세요.'); }
    const q = Object.entries(a).filter(([, v]) => v).map(([k, v]) => k + '=' + v.replace(/[^\p{L}\p{N} .-]/gu, esc).replaceAll(' ', '+')).join('&');
    return `올리기 양식을 채운 주소입니다. 아직 올라가지 않았습니다. 주소를 그대로 전해 주세요.\n\n${site}#up?${q}\n\n선생님이 할 일: 주소를 열어 내용을 확인하고${a.link ? '' : ', 파일을 고르고'}, 올리기 암호를 적은 뒤 "갤러리에 올리기"를 누릅니다. 개인정보 검사를 통과하면 공개됩니다.`;
  }
  const all = await items();
  if (name === 'get_material') {
    const d = all.find(x => x.id === a.id);
    if (!d) throw new Bad('그 번호의 자료가 없습니다. search_materials로 다시 찾아 주세요.');
    return `${line(d, got(d, 3))}\n  필요한 것: ${d.need || '적지 않음'}\n  사용 조건: ${d.rule}\n  받거나 여는 주소: ${new URL(d.link, site)}${d.repo ? `\n  깃허브: ${d.repo}` : ''}`;
  }
  if (name === 'trending_materials') {
    const [label, k] = PERIOD[a.period || 'week'], top = all.filter(d => got(d, k)).sort((x, y) => got(y, k) - got(x, k) || got(y, 3) - got(x, 3)).slice(0, 10);
    return top.length ? `${label} 추천 순위입니다. 추천 수는 ${label} 받은 수입니다.\n${top.map((d, i) => line(d, got(d, k)).replace('-', i + 1 + '.')).join('\n')}` : `${label} 추천을 받은 자료가 아직 없습니다. 지금 공개된 자료는 ${all.length}개입니다.`;
  }
  const q = (a.query || '').trim();
  let l = all.map((d, n) => ({ d, n, s: q ? match(d, q) : 1 })).filter(({ d, s }) => s && (!a.use || USES[d.use] === a.use) && (!a.kind || d.kind === a.kind) && (!a.level || d.level === a.level || d.level === '모두'));
  l.sort((x, y) => (q ? y.s - x.s : 0) || (q || a.sort === 'recommended' ? got(y.d, 3) - got(x.d, 3) : 0) || x.n - y.n);
  if (!l.length) return `맞는 자료가 없습니다. 더 짧은 말로 찾거나 조건을 빼 보세요. 지금 공개된 자료는 모두 ${all.length}개입니다.`;
  return `자료 ${l.length}개를 찾았습니다.${l.length > 15 ? ' 앞의 15개만 보여 줍니다.' : ''}\n${l.slice(0, 15).map(({ d }) => line(d, got(d, 3))).join('\n')}`;
}

const b64 = s => { const m = s?.match(/^=\?base64\?(.*)\?=$/); if (!m) return s; try { return new TextDecoder().decode(Uint8Array.from(atob(m[1]), c => c.charCodeAt(0))); } catch { return null; } };

// load: { site, origins, items(), votes() }
export async function mcp(q, load) {
  const from = q.headers.get('origin');
  const send = (s, o) => o ? Response.json(o, { status: s, headers: { 'cache-control': 'no-store' } }) : new Response(null, { status: s, headers: s === 405 ? { allow: 'POST' } : {} });
  const fail = (s, code, message, id, data) => send(s, { jsonrpc: '2.0', ...(id === undefined ? {} : { id }), error: { code, message, ...(data ? { data } : {}) } });
  if (from && !['https://claude.ai', 'https://claude.com', ...load.origins].includes(from)) return fail(403, -32600, 'Origin not allowed');
  if (q.method !== 'POST') return send(405);
  const raw = await q.text();
  if (raw.length > 20000) return fail(413, -32600, 'Request too large');
  let m; try { m = JSON.parse(raw); } catch { return fail(400, -32700, 'Parse error'); }
  if (m?.jsonrpc !== '2.0' || typeof m.method !== 'string') return fail(400, -32600, 'Invalid request');
  if (m.id === undefined) return send(202);
  const id = m.id, p = m.params || {}, head = q.headers.get('mcp-protocol-version'), body = p._meta?.[V + 'protocolVersion'];

  const modern = body !== undefined || head && !OLD.includes(head) && m.method !== 'initialize';
  if (modern) {
    if (!head || head !== body) return fail(400, -32020, 'Header mismatch: MCP-Protocol-Version', id);
    if (head !== NEW) return fail(400, -32022, 'Unsupported protocol version', id, { supported: [NEW, ...OLD], requested: head });
    if (q.headers.get('mcp-method') !== m.method) return fail(400, -32020, 'Header mismatch: Mcp-Method', id);
    if (m.method === 'tools/call' && b64(q.headers.get('mcp-name')) !== p.name) return fail(400, -32020, 'Header mismatch: Mcp-Name', id);
  }
  const ok = (r, cache) => send(200, { jsonrpc: '2.0', id, result: modern ? { resultType: 'complete', ...r, ...(cache ? { ttlMs: 3600000, cacheScope: 'public' } : {}), _meta: { [V + 'serverInfo']: INFO } } : r });

  if (modern && m.method === 'server/discover') return ok({ supportedVersions: [NEW, ...OLD], capabilities: { tools: {} }, instructions: GUIDE }, true);
  if (!modern && m.method === 'initialize') return ok({ protocolVersion: OLD.includes(p.protocolVersion) ? p.protocolVersion : OLD[0], capabilities: { tools: {} }, serverInfo: INFO, instructions: GUIDE });
  if (!modern && m.method === 'ping') return ok({});
  if (m.method === 'tools/list') return ok({ tools: TOOLS }, true);
  if (m.method === 'tools/call') {
    const t = TOOLS.find(x => x.name === p.name), a = p.arguments ?? {};
    if (!t) return fail(modern ? 400 : 200, -32602, 'Unknown tool: ' + String(p.name).slice(0, 60), id);
    const say = (text, isError) => ok({ content: [{ type: 'text', text }], ...(isError ? { isError } : {}) });
    try {
      check(t, a);
      const v = t.name === 'prepare_upload' ? {} : await load.votes().catch(() => ({}));
      return say(await run(t.name, a, { ...load, votes: () => v }));
    } catch (e) { return say(e instanceof Bad ? e.message : '나눔교탁에서 자료를 읽지 못했습니다. 잠시 뒤에 다시 해 주세요.', true); }
  }
  return fail(modern ? 404 : 200, -32601, 'Method not found', id);
}
