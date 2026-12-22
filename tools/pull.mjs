// 올리기 버튼으로 들어온 자료를 가져와 이 맥의 열쇠로 풀고 올릴 자료 폴더에 넣는다
import { constants, createDecipheriv, createPrivateKey, privateDecrypt } from 'node:crypto';
import { appendFileSync, existsSync, readFileSync, renameSync, utimesSync, writeFileSync } from 'node:fs';
import { join } from 'node:path';

const [conf, inbox] = process.argv.slice(2), seenFile = join(conf, 'received.txt');
const { url, token } = JSON.parse(readFileSync(join(conf, 'relay.json'), 'utf8'));
const key = createPrivateKey(readFileSync(join(conf, 'private.pem')));
const seen = new Map(existsSync(seenFile) ? readFileSync(seenFile, 'utf8').split('\n').filter(Boolean).map(l => l.split(' ')) : []);
const call = (p, method = 'GET') => fetch(url + p, { method, headers: { authorization: `Bearer ${token}` }, signal: AbortSignal.timeout(90000) });
const note = (id, how) => { seen.set(id, how); appendFileSync(seenFile, `${id} ${how}\n`); };

function open(b) {
  const aes = privateDecrypt({ key, padding: constants.RSA_PKCS1_OAEP_PADDING, oaepHash: 'sha256' }, b.subarray(0, 384));
  const d = createDecipheriv('aes-256-gcm', aes, b.subarray(384, 396));
  d.setAuthTag(b.subarray(-16));
  const x = Buffer.concat([d.update(b.subarray(396, -16)), d.final()]), n = x.readUInt32BE(0);
  const meta = JSON.parse(x.subarray(4, 4 + n).toString('utf8'));
  if (!meta || typeof meta !== 'object' || Array.isArray(meta)) throw new Error('meta');
  return [meta, x.subarray(4 + n)];
}

function put(name, data) {
  const t = join(inbox, '.받는중-' + name), old = Date.now() / 1000 - 60;
  writeFileSync(t, data, { mode: 0o600 });
  utimesSync(t, old, old); // 다 받은 파일이라 이번 실행에서 바로 살핀다
  renameSync(t, join(inbox, name));
}

const r = await call('/list');
if (!r.ok) throw new Error(`접수함이 응답하지 않음(${r.status})`);
for (const id of await r.json()) {
  if (!/^[0-9a-f]{16}$/.test(id) || seen.get(id) === 'bad') continue;
  if (!seen.has(id)) {
    const f = await call('/f/' + id);
    if (!f.ok) continue;
    const raw = Buffer.from(await f.arrayBuffer());
    let meta, data;
    try { [meta, data] = open(raw); } catch { note(id, 'bad'); console.error(`풀 수 없는 접수 자료 ${id}`); continue; }
    // 보낸 사람이 적은 파일 이름은 경로로 쓰지 않는다
    const title = String(meta.title ?? '').normalize('NFC').replace(/[^가-힣A-Za-z0-9 ]/g, '').trim().slice(0, 30) || '접수';
    const ext = data.length ? String(meta.ext ?? '').toLowerCase().replace(/[^a-z0-9]/g, '').slice(0, 8) || 'bin' : 'link';
    const name = `${title}-${id.slice(0, 6)}.${ext}`;
    if (ext === 'link') put(name, JSON.stringify(meta));
    else { put(name + '.json', JSON.stringify(meta)); put(name, data); }
    note(id, 'ok');
  }
  await call('/f/' + id, 'DELETE');
}
