"""대상지 주소 → 계획 수립단위. 행정구역 개편 전 명칭(전라남도, 광주광역시 등)도 함께 찾는다."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from functools import lru_cache

from .db import read_csv

SHORT = {"서울특별시": "서울", "부산광역시": "부산", "대구광역시": "대구", "인천광역시": "인천", "광주광역시": "광주",
         "대전광역시": "대전", "울산광역시": "울산", "세종특별자치시": "세종", "경기도": "경기", "강원특별자치도": "강원",
         "강원도": "강원", "충청북도": "충북", "충청남도": "충남", "전북특별자치도": "전북", "전라북도": "전북",
         "전라남도": "전남", "전남광주통합특별시": "전남광주", "경상북도": "경북", "경상남도": "경남",
         "제주특별자치도": "제주", "제주도": "제주"}
METRO = {"서울특별시", "부산광역시", "대구광역시", "인천광역시", "대전광역시", "울산광역시", "광주광역시",
         "세종특별자치시", "제주특별자치도"}
CAPITAL = {"서울특별시", "인천광역시", "경기도"}
JNGJ = "전남광주통합특별시"


class SiteError(ValueError):
    pass


@dataclass(frozen=True)
class Unit:
    """도시·군기본계획 수립단위. sido는 현재 명칭, sidos는 종전 명칭 포함."""
    sido: str
    name: str                      # 여수시 / 인천광역시 / 광주광역시(종전)
    sidos: tuple[str, ...] = ()
    aliases: tuple[str, ...] = ()  # 여수시, 여수, 종전 시·군명


@dataclass
class Site:
    text: str
    unit: Unit
    districts: list[str] = field(default_factory=list)
    keywords: list[str] = field(default_factory=list)

    @property
    def capital(self) -> bool:
        return self.unit.sido in CAPITAL

    @property
    def jngj(self) -> bool:
        return self.unit.sido == JNGJ


def _stem(name: str) -> str:
    if name in SHORT:
        return SHORT[name]
    return name[:-1] if len(name) >= 3 and name[-1] in "시군" else name


def _sido_alias(full: str) -> set[str]:
    s = SHORT.get(full, full)
    out = {full, s}
    if full in METRO and full != "제주특별자치도":
        out.add(s + "시")
    if full.endswith("도"):
        out.add(s + "도")
    return out


@lru_cache(1)
def table() -> list[dict]:
    rows = []
    for r in read_csv("regions.csv"):
        former = [tuple(x.split(" ", 1)) for x in r["former"].split(";") if x]
        old_sidos = {f[0] for f in former}
        # 광주광역시의 자치구는 종전 광주광역시 도시기본계획 구역
        metro = r["sido"] if r["sido"] in METRO else ("광주광역시" if "광주광역시" in old_sidos else "")
        # 편입된 시·군(군위군 등)의 종전 도는 현재 소속 시·도와 다르므로 시·도 단위 이름에는 이름이 이어진 경우만 넣는다
        cont = {"강원특별자치도": "강원도", "전북특별자치도": "전라북도"}
        sidos = [r["sido"]]
        if r["sido"] in cont:
            sidos.append(cont[r["sido"]])
        if r["sido"] == JNGJ:
            sidos.append("광주광역시" if metro else "전라남도")
        if metro:
            unit = Unit(r["sido"], metro, tuple(sidos), (metro, SHORT[metro]))
        else:
            al = [r["sigungu"], _stem(r["sigungu"])]
            for _, o in former:
                o = o.split(" ")[0]
                al += [o, _stem(o)]
            unit = Unit(r["sido"], r["sigungu"], tuple(sidos), tuple(dict.fromkeys(al)))
        rows.append(dict(r, former=former, unit=unit, sido_alias=set().union(*(_sido_alias(s) for s in {r["sido"], *old_sidos}))))
    # 같은 단위(일반구 여러 개)의 별칭을 합친다
    merged: dict[tuple, Unit] = {}
    for r in rows:
        u = r["unit"]
        k = (u.sido, u.name)
        m = merged.get(k)
        merged[k] = u if not m else Unit(u.sido, u.name, tuple(dict.fromkeys(m.sidos + u.sidos)),
                                         tuple(dict.fromkeys(m.aliases + u.aliases)))
    for r in rows:
        r["unit"] = merged[(r["unit"].sido, r["unit"].name)]
    return rows


@lru_cache(1)
def units() -> list[Unit]:
    return list(dict.fromkeys(r["unit"] for r in table()))


def parse_site(text: str) -> Site:
    tokens = re.sub(r"(?<=시)(?=[가-힣]{1,3}구(\s|$))", " ", re.sub(r"[,()]", " ", text)).split()
    if not tokens:
        raise SiteError("대상지가 비어 있습니다.")
    hits = []
    for r in table():
        names = {r["sigungu"], r["district"]} | {n for _, o in r["former"] for n in o.split(" ")} - {""}
        names.discard("")
        exact = {i for i, t in enumerate(tokens[:4]) if t in names}
        stem = {i for i, t in enumerate(tokens[:3]) if len(t) >= 2 and t in {_stem(n) for n in names if n[-1] in "시군"}}
        sido = {i for i, t in enumerate(tokens[:2]) if t in r["sido_alias"]}
        for sg in ({min(exact)} if exact else set()) | stem:
            with_sido = bool(sido - {sg} and min(sido) < sg)
            hits.append((with_sido, len(exact), sg in exact, r, sg, min(sido) if with_sido else None))
        if not exact and not stem and sido and r["unit"].name in METRO:
            hits.append((True, 0, False, r, None, min(sido)))
    if not hits:
        raise SiteError(f"'{text}'에서 시·군·구를 찾지 못했습니다. 예: 전남 여수시 덕충동")
    # '광주시'처럼 시·도 약칭이면서 다른 도의 시 이름이면 양쪽 모두 후보로 남긴다
    best = max(h[:3] for h in hits)
    if best[1] == 0 and not best[2]:
        cand = [h for h in hits if h[0] and h[4] is not None] or hits
    else:
        cand = [h for h in hits if h[:3] == best]
        if not best[0] and len(tokens) == 1:
            cand += [h for h in hits if h[4] is None]
    us = list(dict.fromkeys(h[3]["unit"] for h in cand))
    if len(us) > 1:
        raise SiteError(f"'{text}'은(는) 여러 지역에 해당합니다: " + ", ".join(
            u.name if u.name in METRO else f"{u.sido} {u.name}" for u in us) + ". 시·도부터 적어 주세요.")
    used = {x for h in cand for x in (h[4], h[5]) if x is not None}
    unit = us[0]
    known = {n for h in cand for n in (h[3]["sigungu"], h[3]["district"]) if n}
    rest = [t for i, t in enumerate(tokens) if i not in used and t not in known]
    dist = []
    if best[1]:
        dist = sorted({h[3]["district"] or h[3]["sigungu"] for h in cand} - {unit.name})
    return Site(text, unit, dist, rest)


_TAIL = r"(?:특별자치시|특별시|광역시|시|군|도)?(?:$|\(|도시|군\s*(?:기본|관리)|종합|기본|관리|공원|경관|교통|광역|중장기|장기|환경|하수|주거|탄소|생활권|지방시대|발전)"


def match_title(title: str) -> list[tuple[str, str, str]]:
    """계획명에서 (시도, 단위, 확신도)를 뽑는다. 후보가 여럿이면 '모호'로 모두 돌려준다."""
    body = re.sub(r"\d{4}\s*년?(\s*목표)?", " ", title)
    tokens = [t for t in re.split(r"[\s·,_\[\]]+", body) if t]
    found: list[tuple[int, Unit]] = []
    for u in units():
        best = 0
        for t in tokens:
            for a in u.aliases:
                if len(a) >= 2 and re.match(re.escape(a) + _TAIL, t):
                    best = max(best, len(a))
        if best:
            found.append((best, u))
    sidos = []
    for full in dict.fromkeys(s for u in units() for s in u.sidos):
        if full not in METRO and any(t in _sido_alias(full) or t.startswith(full) for t in tokens):
            sidos.append(full)
    if found:
        # 제목에 도 이름이 있으면 그 도로 좁힌다
        narrowed = [f for f in found if set(f[1].sidos) & set(sidos)] or found
        conf = "확인" if len(narrowed) == 1 else "모호"
        return [(u.sido, u.name, conf) for _, u in narrowed]
    cur = {s: u.sido for u in units() for s in u.sidos}
    return [(cur[s], "" if s == cur[s] else f"({s})", "확인") for s in sidos]
