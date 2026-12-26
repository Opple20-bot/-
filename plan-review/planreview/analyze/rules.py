"""AI 없이 동작하는 규칙 기반 도출. 모든 결과는 원문 문장과 쪽을 함께 저장한다."""
from __future__ import annotations

import re

from ..db import now
from .quote import locate

NUM = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
POP = re.compile(rf"(?:계획|목표)\s*인구[^\d.]{{0,30}}(?:(?P<y>20\d\d)\s*년[^\d.]{{0,15}})?(?:(?:{NUM})\s*만?\s*[명인]\s*이?\s*(?:감소|증가)[한된]\s*)?(?P<v>{NUM})\s*(?P<m>백만|만|천)?\s*(?P<u>명|인)(?!\s*당)(?!\s*이?\s*(?:감소|증가))")
TARGET = re.compile(r"목표\s*연도[^\d]{0,15}(20\d\d)\s*년?")
METRICS = [
    ("1인당 공원면적", re.compile(rf"1\s*인당\s*(?:도시)?공원\s*(?:조성|결정)?\s*면적[^\d]{{0,20}}(?P<v>{NUM})\s*(?P<u>㎡|m²|m2)")),
    ("시가화예정용지", re.compile(rf"시가화\s*예정\s*용지[^\d,]{{0,12}}(?:(?:{NUM})\s*(?:㎢|km²|천㎡|㎡|ha)\s*(?:감소|증가)[한된]\s*)?(?P<v>{NUM})\s*(?P<u>㎢|km²|천㎡|㎡|ha)(?!\s*(?:감소|증가))")),
    ("온실가스 감축률", re.compile(rf"온실가스[^\d]{{0,30}}(?:20\d\d\s*년[^\d]{{0,20}})?(?P<v>{NUM})\s*(?P<u>%)\s*(?:감축|저감|줄)")),
]
STRUCT = re.compile(r"(?:\d+\s*(?:광역\s*중심|도심|부도심|지역\s*중심|지구\s*중심|생활권\s*중심|중심|거점|발전축|성장축|개발축|축)[\s,·ㆍ\-+~]*(?:및\s*)?){2,}")
STRUCT_WORD = re.compile(r"도심|부도심|지역중심|지구중심|생활권|발전축|성장축|개발축|녹지축|보전축|공간구조")
STRUCT_VERB = re.compile(r"설정|구상|개편|재편|구분|형성|연계|육성|전환|구축")
DIR_WORD = re.compile(r"기본\s*방향|추진\s*전략|발전\s*전략|미래상|비전|기본\s*목표|개발\s*방향")
SECTORS = {"산업": re.compile(r"산업단지|산단|산업용지|특화산업|신산업"), "교통": re.compile(r"철도|고속도로|국도|광역교통|환승|순환도로|공항|항만"),
           "환경": re.compile(r"탄소중립|온실가스|녹지축|생태축|보전|수질|하천|연안")}
SCALE = {None: 1, "": 1, "천": 1e3, "만": 1e4, "백만": 1e6}
BULLET = re.compile(r"\n(?=\s*(?:[□■○●◦❍▪•◇◆▶▮Ÿ\xad➊-➓①-⑳※\-–]|\d+[.)]|[가-하][.)]|제\d+[장절]))|(?<=[다함음임됨])\.\s+|\s(?=[Ÿ▮])")


HEAD = re.compile(r"\s*제\s*\d+\s*[장절편](?:\s.{0,40})?$")
TITLE = [re.compile(p) for p in (r"\s*\d{1,2}\.\s*[가-힣]", r"\s*[가-하]\.\s*\S", r"\s*\d{1,2}\)\s*\S", r"\s*[가-하]\)\s*\S")]
FOREIGN = re.compile(r"기정|종전|당초|상위\s*(?:및\s*관련\s*)?계획|관련\s*계획|선행\s*계획|사례|대안")
BEFORE = re.compile(r"기정|종전|당초|통계청|적용\s*시")
NEXT_POP = re.compile(rf"\s*[,/|]?\s*(?:{NUM})\s*(?:백만|만|천)?\s*(?:명|인)?(?=[\s,/|]|$)")


def segments(text: str, stack: list) -> list[tuple[str, str]]:
    """'5. / 가. / 1) / 가)' 제목으로 나눈다. 종전·타 계획을 다루는 제목 아래면 그 제목을 함께 돌려준다.
    stack은 쪽을 넘어 이어지는 현재 제목 4단계다."""
    out, cur = [], []

    def ctx():
        return next((t for t in stack if t and FOREIGN.search(t)), "")
    for ln in text.split("\n"):
        lv = next((i for i, rx in enumerate(TITLE) if rx.match(ln)), None)
        if lv is not None and len(ln) <= 60 and not re.search(r"[다함음임]\.?\s*$", ln):
            out.append((ctx(), "\n".join(cur)))
            stack[lv:] = [" ".join(ln.split())] + [""] * (3 - lv)
            cur = [ln + "\x1e"]
        else:
            cur.append(ln)
    return [*out, (ctx(), "\n".join(cur))]


def sentences(text: str) -> list[str]:
    out = []
    # 표의 행과 장·절 제목은 앞뒤 문장과 붙이지 않는다. 붙이면 표 머리의 연도가 엉뚱한 값과 짝지어진다.
    text = "\n".join(f"\x1e{ln}\x1e" if " | " in ln or HEAD.match(ln) else ln for ln in text.split("\n"))
    for s in (x for part in text.split("\x1e") for x in BULLET.split(part)):
        s = " ".join(s.split()).lstrip("Ÿ▮\xad■□●○ ")
        if 8 <= len(re.sub(r"\s", "", s)) <= 400:
            out.append(s)
    return out


def _f(cat, label, quote, **k):
    return dict(category=cat, label=label, quote=quote, **k)


def _table_pop(lines: list[str]) -> list[dict]:
    """'구분 | 2030년 | 2040년' 아래 '계획인구 | …' 행. 단위를 알 수 없으면 만들지 않는다."""
    out = []
    for i, ln in enumerate(lines):
        row = re.match(rf"\s*(?:계획|목표)\s*(?:총\s*)?인구\s*(?:\([^)]*\))?[\s|]*(천|만)?\s*(명|인)?[\s|]+(?=\d)", ln)
        if not row or re.search(r"[가-힣]", re.sub(r"[명인만천백]", "", ln[row.end():])):
            continue
        cells = [m for m in re.finditer(rf"({NUM})\s*(백만|만|천)?\s*(명|인)?", ln[row.end():])]
        for h in range(i - 1, max(-1, i - 6), -1):
            ys = [int(y) for y in re.findall(r"(?<!\d)(20\d\d)(?!\d)", lines[h])]
            wordy = len(re.sub(r"구분|현황|단위|비고|년|[^가-힣]", "", lines[h])) > 6  # 연도가 섞인 문장은 표 머리가 아니다
            if not wordy and len(ys) >= 2 and len(ys) == len(cells):
                near = " ".join(lines[max(0, h - 2): i + 1])
                u = (row if row[2] else None) or re.search(r"단위\s*[:：]?\s*(백만|만|천)?\s*(명|인)", near)
                for y, c in zip(ys, cells):
                    if c[3] or u:
                        mul = c[2] if c[3] else u[1]
                        out.append(_f("지표", "계획인구", " ".join(ln.split()), year=y, unit="명",
                                      value=round(float(c[1].replace(",", "")) * SCALE[mul])))
                break
    return out


def extract_page(text: str, keywords: list[str], stack: list | None = None) -> list[dict]:
    out = []
    for ctx, seg in segments(text, stack if stack is not None else [""] * 4):
        for f in _extract(seg, keywords):
            f["context"] = f.get("context") or ctx
            out.append(f)
    return out


def _extract(text: str, keywords: list[str]) -> list[dict]:
    out = []
    lines = text.split("\n")
    out += _table_pop(lines)
    seen_pop = {(f["year"], f["value"]) for f in out}
    for s in sentences(text):
        for m in TARGET.finditer(s):
            out.append(_f("지표", "목표연도", s, value=int(m[1]), year=int(m[1]), unit="년"))
        for m in POP.finditer(s):
            if " | " in s or NEXT_POP.match(s, m.end()):
                continue  # 값이 줄지어 나오는 표의 행. 연도를 정할 수 없으므로 _table_pop에만 맡긴다
            ys = set(re.findall(r"(20\d\d)\s*년", s[: m.start("v")]))
            near = re.search(r"(20\d\d)\s*년?\)?[^\d.,을를]{0,14}$", s[: m.start()])
            y = m["y"] or (near and near[1]) or (ys.pop() if len(ys) == 1 else None)
            v = round(float(m["v"].replace(",", "")) * SCALE[m["m"]])
            if v >= 1000 and (int(y) if y else None, v) not in seen_pop:
                other = BEFORE.search(s[max(0, m.start() - 30): m.start()]) or re.match(r"\s*(?:적용\s*시)", s[m.end():])
                out.append(_f("지표", "계획인구", s, value=v, unit="명", year=int(y) if y else None, context=f"'{other[0].strip()}' 수치" if other else ""))
        for label, rx in METRICS:
            for m in rx.finditer(s):
                ys = set(re.findall(r"(20\d\d)\s*년", s[: m.start("v")]))
                nation = label.startswith("온실가스") and re.search(r"국가|NDC", s)
                out.append(_f("지표", label, s, context="국가 목표" if nation else "", year=int(ys.pop()) if len(ys) == 1 else None, value=float(m["v"].replace(",", "")), unit=m["u"]))
        m = STRUCT.search(s)
        if m:
            out.append(_f("공간구조", re.sub(r"[\s,·ㆍ\-+~및]", "", m[0]), s))
        elif len(STRUCT_WORD.findall(s)) >= 2 and STRUCT_VERB.search(s):
            out.append(_f("공간구조", "서술", s))
        if DIR_WORD.search(s) and len(s) >= 20:
            out.append(_f("개발방향", DIR_WORD.search(s)[0], s))
        for k in keywords:
            if k and k in s:
                out.append(_f("대상지", k, s))
        for sec, rx in SECTORS.items():
            if rx.search(s) and STRUCT_VERB.search(s) and s.rstrip(". ").endswith(("다", "함", "음", "축", "성")):
                out.append(_f("부문", sec, s))
    return out


def run(con, doc_ids: list[int], keywords: list[str]) -> int:
    """이미 있는 결과는 번호를 유지하고 달라진 것만 넣고 뺀다."""
    n = 0
    for d in doc_ids:
        old = {(r["page_no"], r["category"], r["label"], r["value"], r["year"], r["quote"], r["context"]): r["finding_id"]
               for r in con.execute("SELECT * FROM finding WHERE doc_id=? AND method='규칙'", (d,))}
        seen, keep, stack = set(), set(), [""] * 4
        for p in con.execute("SELECT * FROM page WHERE doc_id=? AND flag='' ORDER BY page_no", (d,)).fetchall():
            for f in extract_page(p["text"], keywords, stack):
                once = (f["category"], f["label"], f.get("value"), f.get("year"), f["quote"], f["context"])
                if once in seen or locate(con, d, f["quote"], p["page_no"]) != p["page_no"]:
                    continue
                seen.add(once)
                key = (p["page_no"], *once)
                keep.add(key)
                n += 1
                if key not in old:
                    con.execute("INSERT INTO finding(doc_id,page_no,category,label,value,year,quote,context,unit,verified,method,created_at)"
                                " VALUES(?,?,?,?,?,?,?,?,?,1,'규칙',?)", (d, *key, f.get("unit"), now()))
        con.executemany("DELETE FROM finding WHERE finding_id=?", [(i,) for k, i in old.items() if k not in keep])
    con.commit()
    return n
