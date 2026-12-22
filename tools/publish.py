#!/usr/bin/env python3
"""나눔교탁 자동 공개

올릴 자료 폴더의 파일을 하나씩 살펴
  1) 개인정보를 찾아 가리고
  2) 가린 결과를 처음부터 다시 검사해서
  3) 남은 것이 없으면 저장소에 넣고 공개한다.
안전한지 스스로 확인할 수 없는 파일은 공개하지 않고 '확인필요' 폴더로 옮긴다.
모든 검사는 이 맥 안에서만 한다. 원본은 저장소에 넣지 않는다.

  python3 tools/publish.py ~/올릴자료            가리고 바로 공개
  python3 tools/publish.py ~/올릴자료 --dry-run  결과만 보기(공개도 이동도 하지 않음)

제목이나 만든 사람을 정하려면 '파일이름.확장자.json'을 함께 둔다.
  {"title": "자리 바꾸기", "desc": "...", "by": "창가자리", "use": "학급 운영", "rule": "수정해서 써도 됩니다"}
"""
import argparse
import base64
import csv
import datetime
import hashlib
import html
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
import uuid
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
CONF = Path(os.environ.get('NANUM_CONFIG', Path.home() / '.config/nanum-gyotak'))
MAX = 50 * 1024 * 1024
OFFICE = {'pptx', 'docx', 'xlsx', 'hwpx'}
TEXT = {'txt', 'md', 'csv', 'html', 'htm', 'css', 'js', 'py', 'ino', 'json'}
IMAGE = {'png', 'jpg', 'jpeg'}
USES = ['수업 진행', '퀴즈와 평가', '학급 운영', '생기부와 기록', '행정과 문서', '코딩과 AI']
KINDS = ['웹앱', '프로그램', '코딩 자료', 'PPT', '문서와 시트']


class Hold(Exception):
    """자동으로 공개하면 안 되는 파일"""


# ---------------------------------------------------------------- 탐지
SUR = '김이박최정강조윤장임한오서신권황안송전홍유고문양손배백허남심노하곽성차주우구민류나진지엄채원천방공현함염석선설길왕옥육맹'
NAME = rf'[{SUR}][가-힣]{{2}}'
NOTNAME = set('이러한 이상한 우수한 성실한 조용한 주요한 정확한 유능한 신중한 소중한 고요한 유명한 선정된 지원한 신청한 참여한 이동한 '
              '전체의 우리반 우리의 전학온 장애인 신입생 유치원 남학생 전교생 선생님 이번에 조용히 주어진 지각한 조퇴한 선택한 '
              '지도할 지원할 우선적 전공별 성적별 고학년 이전의 이후의 한국인 정해진'.split())
NOTEND = re.compile(r'(?:하는|되는|있는|없는|하던|했던|받는|받은|스런|학교|학년|학과)$')
RULES = [
    ('주민등록번호', re.compile(r'(?<!\d)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])[-–\s]?[1-8]\d{6}(?!\d)')),
    ('전화번호', re.compile(r'(?<![\d.])(?:\+?82[-.\s]?0?1[016-9]|01[016-9])[-.\s·)]{0,3}\d{3,4}[-.\s·]{0,3}\d{4}(?!\d)')),
    ('전화번호', re.compile(r'(?<![\d.\-])\(?0(?:2|[3-6][1-5]|70|50\d)[-.\s)]{1,2}\d{3,4}[-.\s]\d{4}(?![\d\-])')),
    ('이메일', re.compile(r'[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}')),
    ('계좌번호', re.compile(r'(?:계좌(?:번호)?|은행|뱅크|농협)\s*[:：]?\s*(\d[\d\-\s]{8,18}\d)')),
    ('학번', re.compile(r'(?:학번|학생\s?번호)\s*[:：]?\s*(\d{4,10})')),
    ('생년월일', re.compile(r'(?:생년월일|생일)\s*[:：]?\s*(\d{2,4}\s*[.\-/년]\s*\d{1,2}\s*[.\-/월]\s*\d{1,2})')),
    ('주소', re.compile(r'[가-힣]{1,6}(?:시|군|구|읍|면)\s+[가-힣0-9]{1,12}(?:로|길)\s?(\d+(?:-\d+)?)')),
    ('주소', re.compile(r'(?<!\d)(\d{1,4}동\s?\d{1,4}호)')),
    ('비밀 키', re.compile(r'AIza[\w\-]{30,}|sk-[\w\-]{20,}|gh[pousr]_\w{30,}|github_pat_\w{30,}|AKIA[0-9A-Z]{16}|xox[abpr]-[\w\-]{10,}')),
    ('비밀번호', re.compile(r'(?:비밀번호|비번)\s*[:=：]\s*["\']?([^\s"\'<>,;(){}\[\]]{4,})')),
    ('비밀번호', re.compile(r'(?:password|passwd|api[_-]?key|secret)["\']?\s*[:=]\s*["\']([^\s"\'<>]{6,})["\']', re.I)),
]
NAME_RULES = [
    re.compile(rf'(?:이름|성명|학생명|학생|보호자|학부모|피해자|상담자)(?:\s?(?:이름|성명))?\s*[:：]\s*({NAME}|[{SUR}][가-힣])(?![가-힣])'),
    re.compile(rf'(?:^|\n)\s*(?:학생\s?)?(?:이름|성명|학생명|보호자\s?성명)\s*\n\s*({NAME})(?![가-힣])'),
    re.compile(rf'(?<![가-힣])({NAME})\s?(?:학생|어머니|아버지|어머님|아버님|학부모)(?![가-힣]{{3}})'),
    re.compile(rf'\d\s?학년\s*\d{{1,2}}\s?반\s*(?:\d{{1,2}}\s?번)?\s*({NAME})(?![가-힣])'),
    re.compile(rf'(?<!\d)[1-6]\d{{4}}\s+({NAME})(?![가-힣])'),
]
HEAD = re.compile(r'^\s*(?:학생\s?)?(?:이름|성명|학생명|보호자(?:\s?성명)?|학부모(?:\s?성명)?)\s*$')
TELHEAD = re.compile(r'전화|연락처|휴대|핸드폰|주민|생년월일|학번')
STAND = re.compile(rf'(?:^|(?<=\n))[ \t\d.]*({NAME})[ \t]*(?=\n|$)')
real = lambda n: n not in NOTNAME and not NOTEND.search(n)


def names_in(text):
    out = {m.group(1) for rx in NAME_RULES for m in rx.finditer(text)}
    lone = {m.group(1) for m in STAND.finditer(text)}
    if len(lone) >= 3 and any(HEAD.match(l) for l in text.split('\n')):
        out |= lone
    return {n for n in out if real(n)}


def roster(text, names):
    """이름표처럼 보이는데 확신이 없으면 사람이 본다"""
    lone = {m.group(1) for m in STAND.finditer(text)} - names
    if len({n for n in lone if real(n)}) >= 8:
        raise Hold('이름 목록처럼 보이는 글이 있음')


def spans(text, names=()):
    out = []
    for kind, rx in RULES:
        for m in rx.finditer(text):
            g = 1 if rx.groups else 0
            if m.group(g).strip('*○-.@() \n'):
                out.append((kind, m.start(g), m.end(g)))
    for n in names:
        if n[0].isdigit():  # 학번, 연락처 열에서 모은 번호
            out += [('번호', m.start(), m.end()) for m in re.finditer(r'(?<!\d)' + re.escape(n) + r'(?!\d)', text)]
            continue
        for m in re.finditer(r'(?<![가-힣])' + r'\s?'.join(map(re.escape, n)), text):
            out.append(('이름', m.start() + 1, m.end()))  # 성만 남긴다
    return out


def hide(ch):
    return '○' if '가' <= ch <= '힣' else ch if ch in ' -.@()\n' else '*'


def mask(text, names, seen):
    """길이는 그대로 두고 글자만 바꾼다. 그래서 문서 서식이 깨지지 않는다."""
    s = list(text)
    for kind, a, b in spans(text, names):
        if any(s[i] != hide(text[i]) for i in range(a, b)):
            seen[kind] = seen.get(kind, 0) + 1
        for i in range(a, b):
            s[i] = hide(text[i])
    return ''.join(s)


# ---------------------------------------------------------------- 그림, PDF
_eye = None
RECHECK = False  # 가린 결과를 다시 검사하는 중


def eye(*args):
    global _eye
    if _eye is None:
        src = Path(__file__).with_name('eye.swift')
        cache = Path.home() / 'Library/Caches/nanum-gyotak'
        cache.mkdir(parents=True, exist_ok=True)
        exe = cache / f'eye-{hashlib.sha256(src.read_bytes()).hexdigest()[:12]}'
        if not exe.exists():
            tmp = cache / f'build-{uuid.uuid4().hex}'
            try:
                r = subprocess.run(['xcrun', 'swiftc', '-O', str(src), '-o', str(tmp)], capture_output=True, text=True)
            except OSError:
                raise Hold('그림 검사 도구를 준비하지 못함')
            if r.returncode:
                raise Hold('그림 검사 도구를 준비하지 못함')
            tmp.rename(exe)
        _eye = exe
    try:
        r = subprocess.run([str(_eye), *map(str, args)], capture_output=True, text=True, timeout=120)
    except subprocess.TimeoutExpired:
        raise Hold('그림 검사가 너무 오래 걸림')
    if r.returncode:
        raise Hold(r.stderr.strip().split('\n')[0][:60] or '그림을 검사하지 못함')
    return r.stdout


def image_boxes(path, names, seen):
    d = json.loads(eye('scan', path))
    text, where = '', []
    for l in d['lines']:
        s = l['t'] if len(l['t']) == len(l['c']) else l['t'][:len(l['c'])]
        text += s + '\n'
        where += l['c'][:len(s)] + [None]
    names |= names_in(text)
    roster(text, names)
    if d['people'] > len(d['faces']) and not RECHECK:
        raise Hold('사람은 보이는데 얼굴을 찾지 못한 사진이 있음')
    boxes = []
    for kind, a, b in spans(text, names):
        got = [x for x in where[a:b] if x]
        if got:
            seen[kind] = seen.get(kind, 0) + 1
            boxes += got
    for x, y, w, h in d['faces']:
        seen['얼굴'] = seen.get('얼굴', 0) + 1
        boxes.append([x - w * .15, y - h * .1, w * 1.3, h * 1.45])
    return boxes


def recheck(fn, *a):
    global RECHECK
    old, RECHECK = RECHECK, True
    try:
        return fn(*a)
    finally:
        RECHECK = old


def do_image(data, ext, names, seen, blank=False):
    with tempfile.TemporaryDirectory() as t:
        a, b = Path(t) / f'a.{ext}', Path(t) / f'b.{ext}'
        a.write_bytes(data)
        if blank:
            eye('blank', a, b)
            return b.read_bytes()
        boxes = image_boxes(a, names, seen)
        eye('redact', a, b, json.dumps(boxes))  # 다시 저장하면서 촬영 위치 같은 숨은 정보도 지워진다
        left = {}
        if boxes and not RECHECK and recheck(image_boxes, b, set(names), left):
            raise Hold(f'그림에서 다 가리지 못함({say_seen(left)})')
        return b.read_bytes()


def do_pdf(data, names, seen):
    with tempfile.TemporaryDirectory() as t:
        a, out, pg = Path(t) / 'a.pdf', Path(t) / 'b.pdf', Path(t) / 'p'
        pg.mkdir()
        a.write_bytes(data)
        n, text = eye('pdftext', a).split('\n', 1)
        if int(n) > 60:
            raise Hold('PDF가 60쪽을 넘음')
        names |= names_in(text)
        roster(text, names)
        eye('pdfpages', a, pg)
        pages = sorted(pg.iterdir())
        for p in pages:
            p.write_bytes(do_image(p.read_bytes(), 'jpg', names, seen))
        # 안쪽 글자층, 첨부, 작성자 정보가 남지 않도록 쪽 그림으로 다시 묶는다
        eye('mkpdf', out, *pages)
        return out.read_bytes()


# ---------------------------------------------------------------- 문서
NODE = re.compile(r'>([^<]+)<')
BREAK = re.compile(r'</(?:\w+:)?(?:p|si|c|v|tr|tc|td|th|div|li|h\d|title|option|button|label)>|<(?:\w+:)?(?:br|tab|lineBreak|cr)\b', re.I)
ATTR = re.compile(r'(\s(?:descr|title|alt|name|Target|content|placeholder|value|href|aria-label|tooltip)=")([^"]+)(")')


def xml_text(x):
    """글자 마디를 이어 붙인 글과, 각 글자가 원문에서 있던 자리"""
    s, pos, last = [], [], 0
    for m in NODE.finditer(x):
        if not m.group(1).strip():
            continue
        if s and BREAK.search(x, last, m.start() + 1):
            s.append('\n')
            pos.append(-1)
        s.append(m.group(1))
        pos += range(m.start(1), m.end(1))
        last = m.end(1)
    return ''.join(s), pos


def mask_xml(x, names, seen):
    text, pos = xml_text(x)
    new = mask(text, names, seen)
    if new != text:
        c = list(x)
        for i, p in enumerate(pos):
            if p >= 0:
                c[p] = new[i]
        x = ''.join(c)
    return ATTR.sub(lambda m: m.group(1) + mask(m.group(2), names, seen) + m.group(3), x)


def sheet_names(z):
    """엑셀에서 '이름' 열 아래 값을 모은다"""
    texts = lambda s: ''.join(re.findall(r'<t(?:\s[^>]*)?>([^<]*)</t>', s))
    raw = z.get('xl/sharedStrings.xml', b'').decode('utf-8')
    shared = [texts(si) for si in re.findall(r'<si>(.*?)</si>', raw, re.S)]
    out = set()
    for n, b in z.items():
        if not re.match(r'xl/worksheets/[^/]+\.xml$', n):
            continue
        cols, tel = set(), set()
        for col, at, body in re.findall(r'<c r="([A-Z]+)\d+"([^>]*)(?<!/)>(.*?)</c>', b.decode('utf-8'), re.S):
            v = re.search(r'<v>([^<]*)</v>', body)
            val = shared[int(v.group(1))] if 't="s"' in at and v else texts(body)
            if not val and v and col in tel and re.fullmatch(r'\d{4,}(?:\.0)?', v.group(1)):
                raise Hold('숫자로 저장된 연락처나 번호 열이 있음')
            if HEAD.match(val):
                cols.add(col)
            elif len(val) < 12 and TELHEAD.search(val):
                tel.add(col)
            elif col in tel and re.fullmatch(r'\d[\d\-. ]{3,}', val.strip()):
                out.add(val.strip())
            elif col in cols and re.fullmatch(r'[가-힣]{2,4}', val.strip()):
                out.add(val.strip())
    return out


def do_office(data, ext, names, seen, deep=0):
    if deep > 2:
        raise Hold('파일 안에 파일이 너무 깊게 들어 있음')
    try:
        zf = zipfile.ZipFile(io.BytesIO(data))
        info = [i for i in zf.infolist() if not i.is_dir()]
        if sum(i.file_size for i in info) > 400 * 1024 * 1024 or len(info) > 5000:
            raise Hold('압축을 풀면 너무 큼')
        z = {i.filename: zf.read(i) for i in info}
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError):
        raise Hold('파일이 깨졌거나 암호가 걸려 있음')
    xs = {}
    for n in z:
        if n.lower().endswith(('.xml', '.rels', '.hpf', '.vml', '.txt', '.rdf', '.svg')):
            try:
                xs[n] = z[n].decode('utf-8-sig')
            except UnicodeDecodeError:
                raise Hold('읽을 수 없는 글자가 있음')
            if ';base64,' in xs[n]:
                raise Hold('안에 살펴볼 수 없는 자료가 들어 있음')
    if ext == 'xlsx':
        names |= sheet_names(z)
    plain = {n: x if n.endswith('.txt') else xml_text(x)[0] for n, x in xs.items()}
    for t in plain.values():
        names |= names_in(t)
    for t in plain.values():
        roster(t, names)
    out, thumbs = {}, []
    for n, b in z.items():
        low = n.lower()
        e = low.rsplit('.', 1)[-1]
        if n in xs:
            x = re.sub(r'(<(?:dc:creator|cp:lastModifiedBy|Company|Manager)>)[^<]*(<)', r'\1\2', xs[n])
            x = re.sub(r'(<opf:meta name="(?:creator|lastsaveby)"[^>]*>)[^<]*(<)', r'\1\2', x)
            x = re.sub(r'(\sw:(?:author|initials)=")[^"]*(")', r'\1\2', x)
            if re.search(r'comment|people|person', low):
                x = re.sub(r'(\s(?:\w+:)?(?:name|displayName|userId|initials|author)=")[^"]*(")', r'\1\2', x)
                x = re.sub(r'(<author>)[^<]*(<)', r'\1\2', x)
            out[n] = (mask(x, names, seen) if n.endswith('.txt') else mask_xml(x, names, seen)).encode('utf-8')
        elif e in IMAGE and re.search(r'thumbnail|prvimage', low):
            thumbs.append((n, e))
        elif e in IMAGE:
            out[n] = do_image(b, e, names, seen)
        elif e in OFFICE:
            out[n] = do_office(b, e, names, seen, deep + 1)
        elif low == 'mimetype' or 'printersettings' in low or e in ('fntdata', 'odttf', 'ttf', 'otf'):
            out[n] = b
        else:
            raise Hold(f'살펴볼 수 없는 부분이 들어 있음(.{e[:8]})')
    for n, e in thumbs:  # 미리보기에는 가리기 전 모습이 남으므로, 가린 것이 있으면 비운다
        out[n] = do_image(z[n], e, names, seen, blank=bool(seen))
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w') as w:
        for i in info:
            w.writestr(zipfile.ZipInfo(i.filename), out[i.filename], zipfile.ZIP_STORED if i.filename == 'mimetype' else zipfile.ZIP_DEFLATED)
    return buf.getvalue()


def do_text(data, ext, names, seen):
    for enc in ('utf-8-sig', 'cp949'):
        try:
            s = data.decode(enc)
            break
        except UnicodeDecodeError:
            s = None
    if s is None or '\0' in s:
        raise Hold('읽을 수 없는 글자가 있음')
    if 'PRIVATE KEY-----' in s:
        raise Hold('비밀 키 파일이 들어 있음')
    if ext == 'csv':
        rows = list(csv.reader(io.StringIO(s)))
        for r, row in enumerate(rows):
            for c, v in enumerate(row):
                if len(v) < 12 and TELHEAD.search(v):
                    names |= {q[c].strip() for q in rows[r + 1:] if len(q) > c and re.fullmatch(r'\d[\d\-. ]{3,}', q[c].strip())}
                if HEAD.match(v):
                    names |= {q[c].strip() for q in rows[r + 1:] if len(q) > c and re.fullmatch(r'[가-힣]{2,4}', q[c].strip())}
    pics = []

    def pic(m):
        try:
            raw = base64.b64decode(re.sub(r'\s', '', m.group(2)), validate=True)
        except ValueError:
            raise Hold('안에 든 그림을 읽지 못함')
        pics.append(f'data:image/{m.group(1)};base64,' + base64.b64encode(do_image(raw, 'png' if m.group(1) == 'png' else 'jpg', names, seen)).decode())
        return f'\0{len(pics) - 1}\0'

    s = re.sub(r'data:image/(png|jpe?g);base64,([A-Za-z0-9+/=]+)', pic, s)
    if re.search(r';base64,|"image/(?:png|jpe?g)"\s*:', s):
        raise Hold('안에 살펴볼 수 없는 자료가 들어 있음')
    marked = ext in ('html', 'htm')
    plain = xml_text(s)[0] if marked else s
    names |= names_in(plain) | names_in(s)
    roster(plain, names)
    if marked:
        s = mask_xml(s, names, seen)
    s = mask(s, names, seen)
    return re.sub('\0(\\d+)\0', lambda m: pics[int(m.group(1))], s).encode('utf-8')


def clean(data, ext, names, seen):
    if ext in OFFICE:
        return do_office(data, ext, names, seen)
    if ext == 'pdf':
        return do_pdf(data, names, seen)
    if ext in IMAGE:
        return do_image(data, ext, names, seen)
    if ext in TEXT:
        return do_text(data, ext, names, seen)
    raise Hold({'hwp': '옛 한글 파일(hwp)은 살펴볼 수 없음. hwpx로 저장해 다시 올려 주세요',
                'ppt': '옛 PPT 파일은 살펴볼 수 없음. pptx로 저장해 다시 올려 주세요',
                'exe': '실행 파일은 사람이 확인해야 함', 'msi': '실행 파일은 사람이 확인해야 함',
                'zip': '압축 파일은 풀어서 올려 주세요'}.get(ext, f'살펴볼 수 없는 종류(.{ext})'))


# ---------------------------------------------------------------- 카드 정보
GUESS = [(5, r'파이썬|python|엔트리|스크래치|마이크로비트|아두이노|코딩|인공지능|머신러닝|프로그래밍'), (3, r'생기부|세특|학생부|생활기록|상담|독서 ?기록'),
         (1, r'퀴즈|평가|채점|시험|문제|골든벨|quiz'), (2, r'자리|학급|역할|청소|투표|칭찬|출석|담임'), (4, r'가정통신문|공문|pdf|시간표|서류|업무|행정|계획서|양식')]


def inside(data, ext):
    if ext == 'pptx':
        z = zipfile.ZipFile(io.BytesIO(data))
        if 'ppt/slides/slide1.xml' in z.namelist():
            ls = [html.unescape(l).strip() for l in xml_text(z.read('ppt/slides/slide1.xml').decode('utf-8'))[0].split('\n') if l.strip()]
            return (ls[0] if ls else ''), ' '.join(ls[1:3])
    if ext in ('html', 'htm'):
        s = data.decode('utf-8')
        g = lambda rx: html.unescape((re.search(rx, s, re.I | re.S) or ['', ''])[1]).strip()
        return g(r'<title[^>]*>(.*?)</title>'), g(r'<meta\s+name="description"\s+content="([^"]*)"')
    return '', ''


def card(src, data, ext, side, names, seen):
    t, d = inside(data, ext)
    stem = unicodedata.normalize('NFC', src.stem).replace('_', ' ')
    say = lambda k, alt, n: re.sub(r'\s+', ' ', mask(str(side.get(k) or alt), names, seen)).strip()[:n]
    title, desc, tags = say('title', t if 0 < len(t) <= 40 else stem, 40), say('desc', d, 160), say('tags', '', 80)
    pool = f'{title} {desc} {tags}'
    lv = [n for n, rx in (('초등', r'초등'), ('중등', r'중학|중등'), ('고등', r'고등|고교')) if re.search(rx, pool)]
    kind = 'PPT' if ext == 'pptx' else '웹앱' if ext in ('html', 'htm') else '문서와 시트' if ext in OFFICE | IMAGE | {'pdf', 'csv', 'txt', 'md'} else '코딩 자료'
    pick = lambda k, ok, alt: side[k] if side.get(k) in ok else alt
    use = USES[next((u for u, rx in GUESS if re.search(rx, pool, re.I)), 0)]
    return {'title': title, 'desc': desc or '설명이 아직 없습니다.', 'use': USES.index(pick('use', USES, use)), 'kind': pick('kind', KINDS, kind),
            'level': pick('level', ['모두', '초등', '중등', '고등'], lv[0] if len(lv) == 1 else '모두'), 'by': say('by', '이름 없음', 20),
            'tags': tags.replace(',', ' '), 'rule': say('rule', '쓰기 전에 만든 사람에게 물어봐 주세요', 30),
            'need': say('need', '인터넷 되는 기기' if kind == '웹앱' else '적지 않음', 40), 'date': datetime.date.today().isoformat()}


def first_picture(data, ext):
    if ext in IMAGE:
        return data, ext
    if ext == 'pptx':
        z = zipfile.ZipFile(io.BytesIO(data))
        for k in (1, 2, 3):
            rel = f'ppt/slides/_rels/slide{k}.xml.rels'
            for t in re.findall(r'Target="\.\./(media/[^"]+)"', z.read(rel).decode('utf-8')) if rel in z.namelist() else []:
                e = t.rsplit('.', 1)[-1].lower()
                if e in IMAGE and z.getinfo('ppt/' + t).file_size > 3000:
                    return z.read('ppt/' + t), e
    return None, ''


# ---------------------------------------------------------------- 공개
def git(*a, ok=False):
    r = subprocess.run(['git', '-C', str(REPO), *a], capture_output=True, text=True)
    if r.returncode and not ok:
        sys.exit(f'깃 명령 실패({a[0]}): {r.stderr.strip()[:300]}')
    return r.stdout.strip() if not r.returncode else None


def say_seen(seen):
    return ', '.join(f'{k} {v}곳' for k, v in seen.items())


def link_ok(u, names):
    u = str(u or '')
    if not re.fullmatch(r'https://[A-Za-z0-9.\-]+\.[A-Za-z]{2,}(?::\d+)?(?:[/?#][^\s"\'<>\\]*)?', u) or len(u) > 500:
        raise Hold('주소가 https로 시작하는 올바른 주소가 아님')
    if mask(u, names, {}) != u:
        raise Hold('주소 안에 개인정보처럼 보이는 것이 있음')
    return u


def given_cover(side, names, seen):
    """올린 사람이 고른 카드 그림. 다른 그림처럼 살피고 가린다."""
    if not side.get('cover'):
        return None, ''
    try:
        raw = base64.b64decode(str(side['cover']), validate=True)
    except ValueError:
        raise Hold('카드 그림을 읽지 못함')
    return do_image(raw, 'jpg', names, seen), 'jpg'


def pull(box):
    """올리기 버튼으로 들어온 자료를 가져온다. 실패해도 폴더에 있는 자료는 계속 처리한다."""
    if not (CONF / 'relay.json').exists():
        return
    try:
        r = subprocess.run(['node', str(Path(__file__).with_name('pull.mjs')), str(CONF), str(box)], capture_output=True, text=True, timeout=540)
        err = r.stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as e:
        err = type(e).__name__
    if err:
        print(f'{datetime.datetime.now():%Y-%m-%d %H:%M} 접수함: {err[-300:]}', file=sys.stderr)


def handle(src, dry):
    ext = src.suffix.lower().lstrip('.')
    extra = src if ext == 'link' else src.with_name(src.name + '.json')
    try:
        side = json.loads(extra.read_text('utf-8')) if extra.exists() else {}
        assert isinstance(side, dict)
    except (ValueError, AssertionError):
        raise Hold('함께 둔 정보 파일(.json)을 읽지 못함')
    if src.stat().st_size > MAX:
        raise Hold('50MB를 넘음')
    names, seen, again = names_in('\n'.join(str(v) for k, v in side.items() if k != 'cover')), {}, {}
    link = repo = ''
    if ext == 'link':  # 파일 없이 주소만 올린 자료
        data, link = b'', link_ok(side.get('link'), names)
        repo = str(side.get('repo') or '')
        if repo and not re.fullmatch(r'https://github\.com/[\w.\-]+/[\w.\-]+', repo):
            raise Hold('깃허브 주소가 올바르지 않음')
    else:
        data = clean(src.read_bytes(), ext, names, seen)
    img, e = given_cover(side, names, seen)
    if not link:
        recheck(clean, data, ext, set(names), again)  # 가린 결과를 처음부터 다시 검사
    if again:
        raise Hold(f'가린 뒤에도 남은 것이 있음({say_seen(again)})')
    it = card(src, data, ext, side, names, seen)
    if dry:
        return it, seen, []
    fid = f'{datetime.date.today():%y%m%d}-{uuid.uuid4().hex[:8]}'
    made, it = [], {'id': fid, **it, 'link': link or f'files/{fid}.{ext}'}
    if repo:
        it['repo'] = repo
    if not link:
        f = REPO / 'files' / f'{fid}.{ext}'
        f.parent.mkdir(exist_ok=True)
        f.write_bytes(data)
        made.append(f)
        if it['kind'] != '웹앱':
            it['file'] = re.sub(r'[\\/:*?"<>|]', ' ', it['title']) + '.' + ext
        if not img and not side.get('nocover'):
            img, e = first_picture(data, ext)
    if img:
        c = REPO / 'covers' / f'{fid}.{e}'
        c.parent.mkdir(exist_ok=True)
        c.write_bytes(img)
        made.append(c)
        it['img'] = f'covers/{fid}.{e}'
    return it, seen, made


def main():
    ap = argparse.ArgumentParser(description='개인정보를 가리고 자동으로 공개합니다')
    ap.add_argument('inbox', type=Path, help='올릴 자료 폴더(저장소 밖)')
    ap.add_argument('--dry-run', action='store_true', help='결과만 보고 공개하지 않음')
    ap.add_argument('--now', action='store_true', help='방금 들어온 파일도 바로 처리')
    a = ap.parse_args()
    box = a.inbox.expanduser().resolve()
    if not box.is_dir():
        sys.exit('올릴 자료 폴더를 찾지 못했습니다.')
    if box == REPO or REPO in box.parents:
        sys.exit('올릴 자료 폴더를 저장소 안에 두면 원본이 공개될 수 있습니다. 다른 곳에 두세요.')
    if not a.dry_run:
        if git('status', '--porcelain'):
            sys.exit('저장소에 정리되지 않은 변경이 있어 멈춥니다.')
        git('pull', '--rebase', '-q')
        git('push', '-q')  # 지난번에 못 올린 것이 있으면 마저 올린다
        pull(box)
    todo = [p for p in sorted(box.iterdir()) if p.is_file() and not p.is_symlink() and not p.name.startswith(('.', '~$')) and p.name != '기록.txt'
            and not (p.suffix == '.json' and p.with_suffix('').exists()) and (a.now or time.time() - p.stat().st_mtime > 30)]
    if not todo:
        print('새 자료가 없습니다.')
        return
    cat = REPO / 'items.json'
    items = json.loads(cat.read_text('utf-8')) if cat.exists() else []
    new, made, log, moves = [], [], [], []
    for p in todo:
        try:
            it, seen, files = handle(p, a.dry_run)
            new.append(it)
            made += files
            log.append(f'공개      {it["title"]}  ({say_seen(seen) + " 가림" if seen else "찾은 개인정보 없음"})')
            moves.append((p, '완료'))
        except Hold as h:
            log.append(f'확인필요  {p.name}  ({h})')
            moves.append((p, '확인필요'))
        except Exception as e:  # 뜻밖의 오류가 나면 공개하지 않는다
            log.append(f'확인필요  {p.name}  (처리 중 오류: {type(e).__name__})')
            moves.append((p, '확인필요'))
    if not a.dry_run:
        if new:
            cat.write_text(json.dumps(new[::-1] + items, ensure_ascii=False, indent=1) + '\n', 'utf-8')
            git('add', '--', 'items.json', *[str(f.relative_to(REPO)) for f in made])
            git('-c', 'user.name=nanum-gyotak', '-c', 'user.email=bot@nanum-gyotak.invalid', 'commit', '-q', '-m', f'자료 {len(new)}개 공개')
        for p, where in moves:
            (box / where).mkdir(exist_ok=True)
            for f in (p, p.with_name(p.name + '.json')):
                if f.exists():
                    dest = box / where / f.name
                    shutil.move(str(f), str(dest if not dest.exists() else dest.with_name(f'{int(time.time())}-{f.name}')))
        with (box / '기록.txt').open('a', encoding='utf-8') as f:
            f.writelines(f'{datetime.datetime.now():%Y-%m-%d %H:%M}  {l}\n' for l in log)
        if new and git('push', '-q', ok=True) is None:
            log.append('인터넷 문제로 아직 못 올렸습니다. 다음 실행 때 이어서 올립니다.')
    print('\n'.join(log))


if __name__ == '__main__':
    main()
