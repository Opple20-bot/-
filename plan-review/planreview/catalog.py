"""계획명 분류, 계획기간 해석, 최신성 판정."""
from __future__ import annotations

import re
from datetime import date

from .db import read_csv, upsert_plan
from .regions import match_title, parse_site

# 이름이 겹치는 유형은 좁은 것부터 본다(예: '도시·주거환경정비기본계획'이 '도시기본계획'보다 먼저)
_ORDER = ["R09", "N01", "N02", "N05", "N06", "N08", "N09", "N10", "N11", "N12", "N13", "N14", "N15", "N07", "R07", "R02", "R03", "L06", "L08", "L07",
          "L09", "L10", "L11", "L14", "L15", "L16", "R08", "P01", "P02", "P03", "L03", "L02", "R01", "L01", "R06", "L13",
          "R05", "L12", "N04", "R04", "N03", "L04", "L05"]


def classify(title: str) -> str:
    pat = {r["type_id"]: r["match"] for r in read_csv("plan_types.csv")}
    from .regions import SHORT
    wide = match_title(title)
    whole_sido = bool(wide) and all(u == "" or u.startswith("(") for _, u, _ in wide)
    for tid in _ORDER:
        if not re.search(pat[tid], title):
            continue
        if tid in ("R05", "R06", "R04") and not (whole_sido or any(u in SHORT for _, u, _ in wide)):
            continue
        if tid in ("L12", "L13", "L04") and whole_sido:
            continue
        if tid == "R01" and wide and not whole_sido:
            continue
        return tid
    return ""


def years(title: str) -> tuple[int | None, int | None]:
    m = re.search(r"((?:19|20)\d\d)\s*년?\s*[~∼～\-–]\s*((?:19|20)\d\d)", title)
    if m:
        return int(m[1]), int(m[2])
    m = re.search(r"((?:19|20)\d\d)\s*년?", title)
    return None, int(m[1]) if m else None


def register(con, title: str, *, source_id="", page_url="", default_type="", type_id="", **f) -> int:
    a, b = years(title)
    tid = type_id or classify(title) or default_type or None
    f.setdefault("start_year", a)
    f.setdefault("target_year", b)
    return upsert_plan(con, title, page_url=page_url, regions=match_title(title), type_id=tid, source_id=source_id or None, **f)


def seed(con) -> int:
    n = 0
    for r in read_csv("plans_seed.csv"):
        r = {k: v for k, v in r.items() if v}
        regions = r.pop("regions", "")
        pid = register(con, r.pop("title"), **r)
        for x in filter(None, regions.split(";")):
            if x.startswith("="):  # 시·도까지만 아는 권역계획
                rows = [(s, u) for s, u, _ in match_title(x[1:])]
            else:
                rows = [(parse_site(x).unit.sido, parse_site(x).unit.name)]
            con.executemany("INSERT OR REPLACE INTO plan_region VALUES(?,?,?,'확인')", [(pid, *r) for r in rows])
        con.commit()
        n += 1
    return n


def _date(s: str | None) -> date | None:
    m = re.match(r"(\d{4})(?:-(\d\d))?(?:-(\d\d))?", s or "")
    return date(int(m[1]), int(m[2] or 12), int(m[3] or 28)) if m else None


def currency(con, plan, as_of: date) -> list[str]:
    """최신성 표시. '만료'라고 해서 검토에서 빼지 않는다(국토기본법 제7조제4항 등 종전 계획이 쓰이는 경우가 있음)."""
    out = []
    if plan["status"] in ("안", "수립중"):
        out.append(f"{plan['status']} 단계 – 확정 전이므로 상위계획 근거로 인용 금지")
    elif plan["status"] == "폐지":
        out.append("폐지된 계획")
    elif plan["status"] == "미확인":
        out.append("승인·고시 여부 확인 필요")
    if plan["target_year"] and plan["target_year"] < as_of.year:
        out.append(f"목표연도({plan['target_year']}) 경과 – 차기 계획 유무 확인")
    t = con.execute("SELECT review_years FROM plan_type WHERE type_id=?", (plan["type_id"],)).fetchone()
    d = _date(plan["established_on"])
    if t and t[0] and d and (as_of - d).days > int(t[0]) * 365.25:
        out.append(f"수립 후 {t[0]}년 경과 – 타당성 재검토·변경 여부 확인")
    if not d:
        out.append("승인·고시일 미입력")
    newer = con.execute(
        "SELECT DISTINCT p.title FROM plan p LEFT JOIN plan_region r USING(plan_id) WHERE p.type_id=? AND p.plan_id<>? "
        "AND p.target_year>? AND p.status<>'폐지' AND COALESCE(r.sido||r.unit,'') IN "
        "(SELECT COALESCE(sido||unit,'') FROM plan LEFT JOIN plan_region USING(plan_id) WHERE plan_id=?)",
        (plan["type_id"], plan["plan_id"], plan["target_year"] or 9999, plan["plan_id"])).fetchall()
    if newer:
        out.append("더 늦은 목표연도의 계획 있음: " + ", ".join(r[0] for r in newer[:3]))
    return out or ["현행으로 추정(표시된 정보 기준)"]
