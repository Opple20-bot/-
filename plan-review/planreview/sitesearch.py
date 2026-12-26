"""대상지 → 적용 가능한 계획유형 자리(slot) → 대장에 있는 계획·원문 확보 여부."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from . import catalog
from .db import now
from .regions import METRO, Site, parse_site

PRIORITY = {"필수": 0, "권장": 1, "해당 시": 2}


@dataclass
class Slot:
    type: dict
    plans: list[dict] = field(default_factory=list)

    @property
    def state(self) -> str:
        if any(p["docs"] for p in self.plans):
            return "원문 확보"
        return "목록만 확인" if self.plans else "미확인"


def applicable(t, site: Site) -> bool:
    return {"capital": site.capital, "jngj": site.jngj}.get(t["scope"], True)


def _hit(t, site: Site, regions: list[tuple[str, str, str]], title: str) -> str:
    """'' 이면 관련 없음. 그 밖에는 관련 근거."""
    u = site.unit
    scope = t["scope"]
    if scope in ("national", "capital", "jngj"):
        return "전국·권역 계획" if not regions or any(r[0] == u.sido for r in regions) else ""
    for sido, unit, conf in regions:
        if sido != u.sido:
            continue
        legacy = unit[1:-1] if unit.startswith("(") else None
        if scope == "sido":
            if unit == "" or legacy in u.sidos or (unit == u.name and u.name in METRO):
                return f"종전 {legacy} 계획" if legacy and legacy != u.sido else "시·도 계획"
        elif unit == u.name:
            return "대상 시·군 계획" if conf == "확인" else "지역명 모호 – 확인 필요"
        elif scope == "metro" and (unit == "" or legacy in u.sidos):
            return "권역 포함 여부 확인 필요"
    if scope == "metro" and not regions:
        return "권역 포함 여부 확인 필요"
    return ""


def search(con, site: Site, as_of: date | None = None) -> list[Slot]:
    as_of = as_of or date.today()
    regs: dict[int, list] = {}
    for r in con.execute("SELECT * FROM plan_region"):
        regs.setdefault(r["plan_id"], []).append((r["sido"], r["unit"], r["confidence"]))
    docs = dict(con.execute("SELECT plan_id, COUNT(*) FROM document WHERE extract_status<>'묶음' AND plan_id IS NOT NULL GROUP BY plan_id"))
    slots = []
    for t in con.execute("SELECT * FROM plan_type"):
        if not applicable(t, site):
            continue
        s = Slot(dict(t))
        for p in con.execute("SELECT * FROM plan WHERE type_id=? ORDER BY target_year DESC, established_on DESC", (t["type_id"],)):
            why = _hit(t, site, regs.get(p["plan_id"], []), p["title"])
            if why:
                s.plans.append(dict(p, why=why, docs=docs.get(p["plan_id"], 0), currency=catalog.currency(con, p, as_of)))
        slots.append(s)
    order = {"국가": 0, "광역": 1, "시군": 2, "사업": 3}
    slots.sort(key=lambda s: (order[s.type["level"]], PRIORITY[s.type["priority"]], s.type["type_id"]))
    return slots


def query(t, site: Site) -> str:
    """직접 검색할 때 쓸 검색어."""
    name = {"national": "", "capital": "", "jngj": "전남광주통합특별시 ", "metro": site.unit.name + " 포함 ",
            "sido": site.unit.sidos[-1] + " "}.get(t["scope"], site.unit.name + " ")
    return name + t["name"].replace("·군", "").replace("시·도 ", "").replace("시·군·구 ", "").replace("도종합", "종합")


def save_project(con, name: str, text: str, keywords=(), as_of: date | None = None) -> tuple[int, Site, list[Slot]]:
    site = parse_site(text)
    as_of = as_of or date.today()
    kw = list(dict.fromkeys([*site.keywords, *keywords]))
    con.execute("INSERT INTO project(name,site,sido,unit,keywords,as_of,created_at) VALUES(?,?,?,?,?,?,?) ON CONFLICT(name) DO UPDATE "
                "SET site=excluded.site,sido=excluded.sido,unit=excluded.unit,keywords=excluded.keywords,as_of=excluded.as_of",
                (name, text, site.unit.sido, site.unit.name, ",".join(kw), as_of.isoformat(), now()))
    pid = con.execute("SELECT project_id FROM project WHERE name=?", (name,)).fetchone()[0]
    slots = search(con, site, as_of)
    con.execute("DELETE FROM project_plan WHERE project_id=?", (pid,))
    con.executemany("INSERT INTO project_plan VALUES(?,?,?,?)",
                    [(pid, p["plan_id"], s.type["type_id"], " / ".join(p["currency"])) for s in slots for p in s.plans])
    con.commit()
    return pid, site, slots


def search_gosi(con, terms: list[str], since: str = "", limit: int = 50) -> list:
    if not terms:
        raise ValueError("검색어가 필요합니다.")
    q = "SELECT * FROM gosi WHERE " + " AND ".join("title LIKE ? ESCAPE '\\'" for _ in terms)
    args = ["%" + t.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%" for t in terms]
    if since:
        q += " AND notice_date>=?"
        args.append(since)
    return con.execute(q + " ORDER BY notice_date DESC LIMIT ?", (*args, limit)).fetchall()
