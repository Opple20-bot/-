"""계획 간 상충 '후보'와 정합성 확인항목 도출. 판정이 아니라 검토자가 볼 목록이다."""
from __future__ import annotations

import json
import re

from ..db import now
from ..regions import units

POP_GAP = 0.05   # 계획인구 차이가 이 비율 이상이면 '상충 후보'. 법정 기준이 아닌 실무용 기본값
DEV = re.compile(r"개발|조성|확충|유치|건설|복합화|시가화|고밀")
KEEP = re.compile(r"보전|보존|억제|제한|완충|생태축|개발제한|원형\s*유지")


def _rels(con, project):
    cond = {"": True, "capital": project["sido"] in ("서울특별시", "인천광역시", "경기도"), "jngj": project["sido"] == "전남광주통합특별시"}
    return [r for r in con.execute("SELECT * FROM relation") if cond.get(r["condition"] or "", False)]


def linked(con, project) -> list[tuple]:
    """(하위계획, 상위계획, 근거 관계들). 같은 쌍의 여러 근거는 묶는다."""
    plans: dict[str, list] = {}
    for p in con.execute("SELECT p.* FROM project_plan x JOIN plan p USING(plan_id) WHERE project_id=?", (project["project_id"],)):
        plans.setdefault(p["type_id"], []).append(p)
    pairs: dict[tuple, list] = {}
    for r in _rels(con, project):
        for lo in plans.get(r["lower_type"], []):
            for up in plans.get(r["upper_type"], []):
                pairs.setdefault((lo["plan_id"], up["plan_id"]), [lo, up, []])[2].append(r)
    return [tuple(v) for v in pairs.values()]


def _basis(rels) -> str:
    return "; ".join(dict.fromkeys(f"{r['law']} {r['article']}({r['kind']}, 시행 {r['effective']})" for r in rels))


def _findings(con, plan_id, cat, label=None):
    return con.execute("SELECT f.* FROM finding f JOIN document d USING(doc_id) WHERE d.plan_id=? AND f.category=? AND f.verified=1 AND f.context=''"
                       + (" AND f.label=?" if label else ""), (plan_id, cat, *([label] if label else []))).fetchall()


def _man(v):
    return f"{v / 1e4:,.1f}만 명" if v >= 1e4 else f"{v:,.0f}명"


def run(con, project) -> int:
    con.execute("DELETE FROM review_item WHERE project_id=? AND method='규칙' AND decision='검토 전'", (project["project_id"],))
    done = {(r[0], r[1]) for r in con.execute("SELECT kind, statement FROM review_item WHERE project_id=?", (project["project_id"],))}
    items = []

    def add(kind, topic, grade, text, basis="", ids=()):
        if (kind, text) not in done:
            done.add((kind, text))
            items.append((project["project_id"], kind, topic, grade, text, basis, json.dumps(list(ids)), "규칙", now()))

    unit = next(u for u in units() if (u.sido, u.name) == (project["sido"], project["unit"]))
    names = [a for a in unit.aliases if len(a) >= 2]
    cat = dict(con.execute("SELECT type_id, category FROM plan_type"))
    strong = {"우선", "부합", "기본", "의제"}
    for lo, up, rels in linked(con, project):
        b = _basis(rels)
        t = " ↔ ".join(f"「{p['title']}」" + (f"[{p['status']}]" if p["status"] != "확정" else "") for p in (lo, up))
        firm = any(r["kind"] in strong for r in rels)
        # 철도·환경 같은 다른 부문 계획은 계획기간이 원래 다르므로 종합·공간계획 또는 같은 부문끼리만 본다
        comparable = cat[up["type_id"]] in ("국토", "도시", cat[lo["type_id"]])
        if comparable and lo["target_year"] and up["target_year"] and lo["target_year"] > up["target_year"]:
            add("정합성", "목표연도", "확인", f"{t}: 하위계획 목표연도({lo['target_year']})가 상위계획({up['target_year']})보다 늦음. 상위계획 이후 구간의 지표 근거 확인", b)
        if lo["established_on"] and up["established_on"] and lo["established_on"] < up["established_on"] and firm:
            add("정합성", "수립시점", "확인", f"{t}: 하위계획({lo['established_on']})이 상위계획({up['established_on']})보다 먼저 수립됨. 상위계획 변경내용 반영 여부 확인", b)
        # 상위계획이 시·군 단위가 아니면 우리 지역명이 있는 문장의 인구만 비교한다
        same = con.execute("SELECT COUNT(*) FROM plan_region a JOIN plan_region b ON a.sido=b.sido AND a.unit=b.unit WHERE a.plan_id=? AND b.plan_id=? AND a.unit<>''",
                           (lo["plan_id"], up["plan_id"])).fetchone()[0]
        L, U = _findings(con, lo["plan_id"], "지표", "계획인구"), _findings(con, up["plan_id"], "지표", "계획인구")
        if not same:
            U = [f for f in U if any(n in f["quote"] for n in names)]
        for y in sorted({f["year"] for f in L if f["year"]} & {f["year"] for f in U if f["year"]}):
            a, c = [f for f in L if f["year"] == y], [f for f in U if f["year"] == y]
            gap, x, z = min(((abs(x["value"] - z["value"]) / z["value"], x, z) for x in a for z in c), key=lambda g: g[0])
            if gap > 0.001:
                add("상충", "계획인구", "상충 후보" if gap >= POP_GAP else "차이", f"{t}: {y}년 계획인구 {_man(x['value'])} ↔ {_man(z['value'])} (차이 {gap:.1%})",
                    b, (x["finding_id"], z["finding_id"]))
        if same:
            sl = {f["label"]: f for f in _findings(con, lo["plan_id"], "공간구조") if f["label"] != "서술"}
            su = {f["label"]: f for f in _findings(con, up["plan_id"], "공간구조") if f["label"] != "서술"}
            if sl and su and not set(sl) & set(su):
                x, z = next(iter(sl.values())), next(iter(su.values()))
                add("상충", "공간구조", "상충 후보", f"{t}: 공간구조 표현이 다름({x['label']} ↔ {z['label']})", b, (x["finding_id"], z["finding_id"]))
    # 대상지에 대한 개발·보전 방향이 계획마다 갈리는 경우
    rows = con.execute("SELECT f.*, p.title, p.plan_id pid FROM finding f JOIN document d USING(doc_id) JOIN plan p ON p.plan_id=d.plan_id "
                       "JOIN project_plan x ON x.plan_id=p.plan_id WHERE x.project_id=? AND f.category='대상지' AND f.verified=1 AND f.context=''", (project["project_id"],)).fetchall()
    for k in {r["label"] for r in rows}:
        dev = [r for r in rows if r["label"] == k and DEV.search(r["quote"]) and not KEEP.search(r["quote"])]
        keep = [r for r in rows if r["label"] == k and KEEP.search(r["quote"]) and not DEV.search(r["quote"])]
        pair = next(((a, c) for a in dev for c in keep if a["pid"] != c["pid"]), None)
        if pair:
            a, c = pair
            add("상충", "토지이용 방향", "상충 후보", f"'{k}': 「{a['title']}」은 개발·조성, 「{c['title']}」은 보전·제한 취지로 서술", "문맥 확인 필요", (a["finding_id"], c["finding_id"]))
    con.executemany("INSERT INTO review_item(project_id,kind,topic,grade,statement,basis,finding_ids,method,created_at) VALUES(?,?,?,?,?,?,?,?,?)", items)
    con.commit()
    return len(items)
