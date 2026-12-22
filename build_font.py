"""data/hangul-pieces.json (draw.html로 그린 조각) -> hand.ttf

조합 규칙과 안내 칸 좌표는 draw.html의 choSet / jungSet / jongSet / box와 같다.
조각(벌별)은 단순 글리프, 완성형 11172자는 그 조각을 참조하는 합성 글리프다.
"""
import json
import math
import re
import sys
from datetime import date
from pathlib import Path

import pathops  # skia-pathops: 지운 획을 윤곽선에서 빼는 데 쓴다
from fontTools.fontBuilder import FontBuilder
from fontTools.pens.cu2quPen import Cu2QuPen
from fontTools.pens.ttGlyphPen import TTGlyphPen
from fontTools.ttLib.tables._g_l_y_f import Glyph, GlyphComponent, flagOverlapSimple

HERE = Path(__file__).parent
SRC = Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / "data" / "hangul-pieces.json"
OUT = HERE / "hand.ttf"
FAMILY = "Hand Test"
DEFAULT_OWNER = "huchu21"  # 저작권자 기본값. 사용자가 따로 말한 때만 바꾼다
# 라이선스 설명(name ID 13). 주소(ID 14)는 약관 페이지가 생기면 추가
LICENSE_TEXT = "Commercial license. Use is governed by the seller's terms of use; redistribution of the font file is not permitted."
UPM, ASC, DESC = 1000, 880, -120  # 캔버스 y(아래로 +) -> 폰트 y = ASC - y
OVERLAP_COMPOUND = 0x0400
SIDE = 50  # 영문·숫자·기호의 좌우 여백 (draw-all.html과 같음)

CHO = "ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ"
JUNG = "ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ"
JONG = "ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ"


# --- draw.html 규칙 -----------------------------------------------------------
def has(s, j):
    return JUNG[j] in s


def cho_set(j, t):
    if t:
        return 7 if has("ㅗㅛㅜㅠㅡ", j) else 8 if has("ㅘㅙㅚㅢㅝㅞㅟ", j) else 6
    if has("ㅗㅛㅡ", j):
        return 2
    if has("ㅜㅠ", j):
        return 3
    if has("ㅘㅙㅚㅢ", j):
        return 4
    return 5 if has("ㅝㅞㅟ", j) else 1


def jung_set(c, t):
    return (3 if t else 1) + (0 if CHO[c] in "ㄱㅋ" else 1)


def jong_set(j):
    if has("ㅏㅑㅘ", j):
        return 1
    if has("ㅓㅕㅚㅝㅟㅢㅣ", j):
        return 2
    return 3 if has("ㅐㅒㅔㅖㅙㅞ", j) else 4


CHOBOX = [[80, 120, 460, 720], [180, 80, 640, 420], [180, 70, 640, 360], [100, 100, 450, 440],
          [100, 80, 450, 380], [90, 70, 450, 430], [200, 50, 600, 300], [100, 60, 440, 320]]
JONGBOX = [[200, 620, 680, 320], [200, 620, 680, 320], [200, 620, 680, 320], [180, 640, 640, 300]]


def jung_box(j, final):
    if has("ㅗㅛㅡ", j):
        return [80, 340, 840, 240] if final else [80, 480, 840, 380]
    if has("ㅜㅠ", j):
        return [80, 360, 840, 240] if final else [80, 480, 840, 440]
    if has("ㅘㅙㅚㅢㅝㅞㅟ", j):
        return [80, 40, 860, 560] if final else [80, 60, 860, 880]
    return [600, 40, 320, 540] if final else [600, 60, 320, 880]


def box(kind, i, s):
    if kind == "cho":
        return CHOBOX[s - 1]
    if kind == "jong":
        return JONGBOX[s - 1]
    return jung_box(i, s > 2)


SETS = {"cho": (len(CHO), 8), "jung": (len(JUNG), 4), "jong": (len(JONG), 4)}


CUTS = {}  # 지운 획: 'cho-1-3' → [{r, a, p}]. 없으면 비어 있음 (옛 json)


def find(glyphs, kind, i, s):
    """해당 벌이 없으면 같은 글자의 다른 벌 (draw.html의 find)."""
    for k in [s, *range(1, SETS[kind][1] + 1)]:
        strokes = glyphs.get(f"{kind}-{k}-{i}")
        if strokes:
            return strokes, box(kind, i, k), CUTS.get(f"{kind}-{k}-{i}", [])
    return None


def parts(c, j, t):
    p = [("cho", c, cho_set(j, t)), ("jung", j, jung_set(c, t))]
    if t:
        p.append(("jong", t - 1, jong_set(j)))
    return p


def placed(glyphs, kind, i, s):
    """조각의 획을 목표 칸으로 옮긴 좌표. 굵기는 늘리지 않는다."""
    f = find(glyphs, kind, i, s)
    if not f:
        return [], []
    strokes, a, cuts = f
    b = box(kind, i, s)
    mv = lambda st: [(b[0] + (x - a[0]) * b[2] / a[2], b[1] + (y - a[1]) * b[3] / a[3]) for x, y in st]
    return [mv(st) for st in strokes], [(mv(c["p"]), c["r"]) for c in cuts]


# --- 한글 낱자 (호환 자모 U+3131~3163) -----------------------------------------
JAMO = "ㄱㄲㄳㄴㄵㄶㄷㄸㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅃㅄㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ" + JUNG  # 순서 = U+3131부터
JAMO_BOX = {"cho": (640, 640), "jong": (900, 560), "jung": (720, 820)}  # 낱자가 들어갈 최대 크기
JAMO_PREF = {"cho": (4, 6, 5, 3, 2, 8, 7, 1), "jong": (1, 2, 3, 4), "jung": (1, 2, 3, 4)}
JAMO_CX, JAMO_CY = 500, 470  # 칸(폭 1000) 안에서의 가운데


def jamo_strokes(glyphs, ch):
    """낱자 하나를 그린 조각에서 가져와 비율 그대로 가운데에 놓는다.
    홑자음=초성, 겹자음(ㄳㄵ…)=받침, 모음=중성 조각. 조각이 없으면 ([], [])."""
    if ch in JUNG:
        kind, i = "jung", JUNG.index(ch)
    elif ch in CHO:
        kind, i = "cho", CHO.index(ch)
    else:
        kind, i = "jong", JONG.index(ch)
    for k in JAMO_PREF[kind]:
        strokes = glyphs.get(f"{kind}-{k}-{i}")
        if not strokes:
            continue
        cuts = CUTS.get(f"{kind}-{k}-{i}", [])
        a = box(kind, i, k)
        mw, mh = JAMO_BOX[kind]
        f = min(mw / a[2], mh / a[3])
        w, h = a[2] * f, a[3] * f
        x0, y0 = JAMO_CX - w / 2, JAMO_CY - h / 2
        mv = lambda st: [(x0 + (x - a[0]) * f, y0 + (y - a[1]) * f) for x, y in st]
        return [mv(st) for st in strokes], [(mv(c["p"]), c["r"]) for c in cuts]
    return [], []


# --- 외곽선 --------------------------------------------------------------------
def simplify(pts, tol=1.5):
    """Ramer-Douglas-Peucker: 손떨림 수준의 점만 줄인다."""
    if len(pts) < 3:
        return pts
    (ax, ay), (bx, by) = pts[0], pts[-1]
    dx, dy = bx - ax, by - ay
    n = dx * dx + dy * dy

    def dist(p):
        u = 0 if not n else max(0, min(1, ((p[0] - ax) * dx + (p[1] - ay) * dy) / n))
        return math.hypot(p[0] - ax - u * dx, p[1] - ay - u * dy)

    k = max(range(1, len(pts) - 1), key=lambda m: dist(pts[m]))
    if dist(pts[k]) <= tol:
        return [pts[0], pts[-1]]
    return simplify(pts[:k + 1], tol)[:-1] + simplify(pts[k:], tol)


def arc(pen, cx, cy, r, start, sweep, n):
    """start 각도에서 시계 방향으로 sweep만큼, 2차 곡선 n개."""
    step = sweep / n
    off = r / math.cos(step / 2)
    for k in range(n):
        mid, end = start - step * (k + 0.5), start - step * (k + 1)
        pen.qCurveTo((round(cx + off * math.cos(mid)), round(cy + off * math.sin(mid))),
                     (round(cx + r * math.cos(end)), round(cy + r * math.sin(end))))


def capsule(pen, p, q, r):
    """선분 p-q의 둥근 끝 외곽선. 모두 같은 방향이라 겹쳐도 채워진다."""
    def at(c, ang):
        return round(c[0] + r * math.cos(ang)), round(c[1] + r * math.sin(ang))

    if p == q:  # 점
        pen.moveTo(at(p, 0))
        arc(pen, *p, r, 0, 2 * math.pi, 8)
    else:
        d = math.atan2(q[1] - p[1], q[0] - p[0])
        left, right = d + math.pi / 2, d - math.pi / 2
        pen.moveTo(at(p, left))
        pen.lineTo(at(q, left))
        arc(pen, *q, r, left, math.pi, 4)
        pen.lineTo(at(p, right))
        arc(pen, *p, r, right, math.pi, 4)
    pen.closePath()


def _capsules(pen, strokes, r):
    for st in strokes:
        pts = simplify([(x, ASC - y) for x, y in st])
        if len(pts) == 2 and pts[0] == pts[1]:
            pts = pts[:1]
        for p, q in zip(pts, pts[1:] or pts):
            capsule(pen, p, q, r)


def outline(strokes, r, cuts=()):
    """굵은 획 모양 − 지운 획 모양. 지운 획(cuts)이 없으면 예전과 똑같이 만든다."""
    pen = TTGlyphPen(None)
    if cuts and strokes:
        a, b = pathops.Path(), pathops.Path()
        _capsules(a.getPen(), strokes, r)
        for pts, cr in cuts:
            _capsules(b.getPen(), [pts], cr)
        res = pathops.op(a, b, pathops.PathOp.DIFFERENCE, fix_winding=True, keep_starting_points=False)
        res.draw(Cu2QuPen(pen, 1.0, reverse_direction=False))
    else:
        _capsules(pen, strokes, r)
    g = pen.glyph()
    if g.numberOfContours:
        g.flags[0] |= flagOverlapSimple
    return g


def composite(names):
    g = Glyph()
    g.numberOfContours = -1
    g.components = []
    for name in names:
        c = GlyphComponent()
        c.glyphName, c.x, c.y, c.flags = name, 0, 0, 0x0004  # ROUND_XY_TO_GRID
        g.components.append(c)
    g.components[0].flags |= OVERLAP_COMPOUND
    return g


def ask_name():
    """글꼴 이름: 두 번째 인자, 없으면 물어본다. 그냥 Enter면 기본 이름."""
    if len(sys.argv) > 2:
        name = sys.argv[2]
    elif sys.stdin.isatty():
        name = input(f"글꼴 이름 (Enter = {FAMILY}): ")
    else:
        name = ""
    return re.sub(r'[\\/:*?"<>|]', "", name).strip()


def ask_owner():
    """저작권자 이름: 세 번째 인자, 없으면 물어본다. 비우면 기본값(huchu21)."""
    if len(sys.argv) > 3:
        owner = sys.argv[3]
    elif sys.stdin.isatty():
        try:
            owner = input(f"저작권자 이름 (Enter = {DEFAULT_OWNER}): ")
        except EOFError:
            owner = ""
    else:
        owner = ""
    return owner.strip() or DEFAULT_OWNER


def main():
    name_in = ask_name()
    owner = ask_owner()
    copyright_text = f"Copyright (c) {date.today().year}" + (f" {owner}" if owner else "") + ". All rights reserved."
    family = name_in or FAMILY
    out = HERE / f"{name_in}.ttf" if name_in else OUT
    # PostScript 이름은 영문·숫자만 허용. 한글 이름이면 코드값으로 만든다
    ps = re.sub(r"[^A-Za-z0-9]", "", family) if family.isascii() else ""
    ps = (ps or "Hand" + "".join(f"{ord(c):X}" for c in family))[:50] + "-Regular"
    data = json.loads(SRC.read_text(encoding="utf-8"))
    glyphs, radius = data["glyphs"], data["pen"] / 2
    CUTS.update(data.get("cuts") or {})

    notdef = TTGlyphPen(None)
    for pts in ([(100, 0), (100, 700), (600, 700), (600, 0)], [(150, 50), (550, 50), (550, 650), (150, 650)]):
        notdef.moveTo(pts[0])
        for p in pts[1:]:
            notdef.lineTo(p)
        notdef.closePath()
    glyf = {".notdef": notdef.glyph(), "space": Glyph()}
    cmap, width = {0x20: "space"}, {".notdef": 700, "space": 350}

    # 영문·숫자·기호: etc-1-<문자 코드>. 폭은 그린 획에 맞춘다
    # 범위를 고정하지 않고 저장된 etc-1-* 를 전부 읽는다 (기호를 늘려도 이 파일은 안 고쳐도 됨)
    etc_codes = sorted(int(k[6:]) for k in glyphs if re.fullmatch(r"etc-1-\d+", k)
                       and int(k[6:]) > 0x20 and int(k[6:]) not in range(0xAC00, 0xD7A4)
                       and not 0x3131 <= int(k[6:]) <= 0x3163)
    for code in etc_codes:
        strokes = glyphs.get(f"etc-1-{code}")
        if not strokes:
            continue
        xs = [x for st in strokes for x, _ in st]
        dx = SIDE + radius - min(xs)
        name = f"uni{code:04X}"
        ecuts = [([(x + dx, y) for x, y in c["p"]], c["r"]) for c in CUTS.get(f"etc-1-{code}", [])]
        glyf[name] = outline([[(x + dx, y) for x, y in st] for st in strokes], radius, ecuts)
        cmap[code] = name
        width[name] = round(max(xs) - min(xs) + data["pen"] + SIDE * 2)

    empty = []
    for kind, (count, sets) in SETS.items():
        for s in range(1, sets + 1):
            for i in range(count):
                name = f"{kind}{s}_{i}"
                strokes, cuts = placed(glyphs, kind, i, s)
                if not strokes and s == 1:
                    empty.append(f"{kind}-{i}")
                glyf[name] = outline(strokes, radius, cuts)

    for n in range(11172):
        name = f"uni{0xAC00 + n:04X}"
        glyf[name] = composite([f"{k}{s}_{i}" for k, i, s in parts(n // 588, n % 588 // 28, n % 28)])
        cmap[0xAC00 + n] = name

    for n, ch in enumerate(JAMO):
        strokes, cuts = jamo_strokes(glyphs, ch)
        if not strokes:
            empty.append(f"낱자 {ch}")
            continue
        name = f"uni{0x3131 + n:04X}"
        glyf[name] = outline(strokes, radius, cuts)
        cmap[0x3131 + n] = name
        width[name] = UPM

    order = list(glyf)
    fb = FontBuilder(UPM, isTTF=True)
    fb.setupGlyphOrder(order)
    fb.setupCharacterMap(cmap)
    fb.setupGlyf(glyf)
    table = fb.font["glyf"]
    fb.setupHorizontalMetrics({n: (width.get(n, UPM), getattr(table[n], "xMin", 0)) for n in order})
    top = max(getattr(table[n], "yMax", 0) for n in order)
    bottom = min(getattr(table[n], "yMin", 0) for n in order)
    fb.setupHorizontalHeader(ascent=ASC, descent=DESC)
    fb.setupNameTable({"familyName": family, "styleName": "Regular",
                       "uniqueFontIdentifier": ps, "fullName": family,
                       "psName": ps, "version": "Version 0.1",
                       "copyright": copyright_text,
                       "licenseDescription": LICENSE_TEXT})
    # 코드 페이지 949(bit 19), 유니코드 범위 Hangul Syllables(bit 56)
    fb.setupOS2(sTypoAscender=ASC, sTypoDescender=DESC, sTypoLineGap=0,
                usWinAscent=max(ASC, top), usWinDescent=max(-DESC, -bottom),
                fsType=8,  # 편집 가능 임베딩: 문서에 넣어 쓰기는 허용, 재배포는 약관으로 제한
                ulCodePageRange1=(1 << 19) | 1, ulUnicodeRange2=1 << (56 - 32))
    fb.setupPost(keepGlyphNames=False)
    fb.save(out)

    print(f"{out.name} (글꼴 이름 {family}): {out.stat().st_size / 1024:.0f} KB, 그린 조각 {len(glyphs)}개, pen {data['pen']}")
    print(f"한글 낱자: {sum(1 for c in cmap if 0x3131 <= c <= 0x3163)}/{len(JAMO)}")
    print(f"지운 획 반영: 조각 {len(CUTS)}개")
    print("획이 없는 한글 조각:", empty or "없음")
    missing = "".join(chr(c) for c in range(0x21, 0x7F) if c not in cmap)
    print(f"영문·숫자·기호: {94 - len(missing)}/94" + (f", 안 그림: {missing}" if missing else ""))
    extra = "".join(chr(c) for c in sorted(cmap) if c > 0x7E and not 0xAC00 <= c <= 0xD7A3 and not 0x3131 <= c <= 0x3163)
    print(f"추가 기호: {len(extra)}개 " + extra.encode(sys.stdout.encoding or "utf-8", "replace").decode(sys.stdout.encoding or "utf-8"))


if __name__ == "__main__":
    main()
