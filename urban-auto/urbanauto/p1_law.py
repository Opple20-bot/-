"""P1 법령검토: 조문 저장, 개정 비교, 인용 검증, 이행절차 스크리닝."""
from __future__ import annotations

import difflib
import json
import re
from pathlib import Path

from openpyxl import Workbook

from . import rules, xl
from .db import Database, now
from .errors import InputError
from .providers import parse_law_json

_ART = r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?"
_CITE = re.compile(r"[「｢]([^」｣]+)[」｣]\s*(?:\([^)]*\)\s*)?" + _ART)
_FOLLOW = re.compile(r"\s*(?:제\d+항\s*)?(?:제\d+호\s*)?(?:,|ㆍ|·|및|와|과|또는)\s*" + _ART)


# 보고서에서 흔히 쓰는 약칭. 필요하면 추가한다.
ALIASES = {
    "국토계획법": "국토의 계획 및 이용에 관한 법률",
    "국토계획법 시행령": "국토의 계획 및 이용에 관한 법률 시행령",
    "도시정비법": "도시 및 주거환경정비법",
    "산업입지법": "산업입지 및 개발에 관한 법률",
    "공원녹지법": "도시공원 및 녹지 등에 관한 법률",
}


def article_label(no: str, branch: str | None = None) -> str:
    return f"제{int(no)}조" + (f"의{int(branch)}" if branch else "")


# ── 저장 ─────────────────────────────────────
def store_law(db: Database, law: dict) -> dict:
    """law = {name, law_id, mst, promulgated, effective, articles}. 같은 판이면 다시 저장하지 않는다."""
    if not law.get("effective") or not law.get("articles"):
        raise InputError("시행일자 또는 조문이 비어 있어 저장하지 않았습니다.")
    with db.connect() as con:
        con.execute("INSERT INTO law(name, law_id) VALUES (?,?) ON CONFLICT(name) DO UPDATE SET law_id=excluded.law_id",
                    (law["name"], law.get("law_id", "")))
        ref = con.execute("SELECT id FROM law WHERE name=?", (law["name"],)).fetchone()["id"]
        old = con.execute("SELECT id FROM law_version WHERE law_ref=? AND mst=? AND effective=?",
                          (ref, law["mst"], law["effective"])).fetchone()
        if old:
            return {"version_id": old["id"], "new": False}
        vid = con.execute("INSERT INTO law_version(law_ref, mst, promulgated, effective, fetched_at) VALUES (?,?,?,?,?)",
                          (ref, law["mst"], law.get("promulgated", ""), law["effective"], now())).lastrowid
        con.executemany("INSERT INTO law_article VALUES (?,?,?,?)",
                        [(vid, a["article"], a["title"], a["body"]) for a in law["articles"]])
        return {"version_id": vid, "new": True}


def import_law_file(db: Database, path: str | Path) -> dict:
    """API를 쓸 수 없을 때: 저장해 둔 JSON 파일을 읽는다(법제처 본문 JSON + meta)."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    return store_law(db, {**data["meta"], "articles": parse_law_json(data)})


def update_watchlist(db: Database, client, names: list[str] | None = None) -> list[dict]:
    """등록 법령을 조회해 새 판이 있으면 저장하고 개정 조문 수를 알려준다. 한 건의 실패가 전체를 멈추지 않는다."""
    if names is None:
        with db.connect() as con:
            names = [r["name"] for r in con.execute("SELECT name FROM law WHERE watch=1 ORDER BY name")]
    out = []
    for name in names:
        try:
            res = store_law(db, client.fetch(name))
            versions = law_versions(db, name)
            changes = len(diff_versions(db, versions[1]["id"], versions[0]["id"])) \
                if res["new"] and len(versions) > 1 else 0
            out.append({"법령": name, "결과": "새 판 저장" if res["new"] else "변경 없음",
                        "시행일": versions[0]["effective"], "변경 조문": changes})
        except Exception as e:      # 목록 처리: 사유를 남기고 다음 법령으로
            out.append({"법령": name, "결과": f"실패: {e}", "시행일": "", "변경 조문": None})
    return out


def law_versions(db: Database, name: str) -> list[dict]:
    with db.connect() as con:
        return [dict(r) for r in con.execute(
            "SELECT v.* FROM law_version v JOIN law l ON l.id=v.law_ref WHERE l.name=?"
            " ORDER BY v.effective DESC, v.id DESC", (name,))]


def laws(db: Database) -> list[dict]:
    with db.connect() as con:
        return [dict(r) for r in con.execute(
            "SELECT l.name, COUNT(v.id) AS versions, MAX(v.effective) AS effective, MAX(v.fetched_at) AS fetched_at"
            " FROM law l LEFT JOIN law_version v ON v.law_ref=l.id GROUP BY l.id ORDER BY l.name")]


# ── 비교 ─────────────────────────────────────
def _norm(text: str) -> str:
    text = re.sub(r"[<\[](?:개정|신설|전문개정|본조신설|제목개정)[^>\]]*[>\]]", "", text)   # 개정이력 표기만 바뀐 것은 제외
    return re.sub(r"\s+", " ", text).strip()


def _key(article: str) -> tuple[int, int]:
    m = re.match(_ART, article)
    return int(m[1]), int(m[2] or 0)


def mark_diff(old: str, new: str) -> str:
    """바뀐 부분을 [-삭제-]{+추가+}로 표시한다. 어절 단위."""
    a, b = re.findall(r"\s+|\S+", old), re.findall(r"\s+|\S+", new)
    out = []
    for op, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op == "equal":
            out.append("".join(a[i1:i2]))
            continue
        if i2 > i1:
            out.append("[-" + "".join(a[i1:i2]) + "-]")
        if j2 > j1:
            out.append("{+" + "".join(b[j1:j2]) + "+}")
    return "".join(out)


def _articles(db: Database, version_id: int) -> dict[str, dict]:
    with db.connect() as con:
        return {r["article"]: dict(r) for r in con.execute("SELECT * FROM law_article WHERE version_id=?", (version_id,))}


def diff_versions(db: Database, old_id: int, new_id: int) -> list[dict]:
    a, b = _articles(db, old_id), _articles(db, new_id)
    out = []
    for art in sorted(set(a) | set(b), key=_key):
        o, n = a.get(art), b.get(art)
        if o and n:
            if _norm(o["title"] + o["body"]) == _norm(n["title"] + n["body"]):
                continue
            kind, text = "변경", mark_diff(_norm(o["body"]), _norm(n["body"]))
        else:
            kind, text = ("신설", "") if n else ("삭제", "")
        out.append({"조문": art, "제목": (n or o)["title"], "구분": kind, "개정 전": o["body"] if o else "",
                    "개정 후": n["body"] if n else "", "변경 표시": text})
    return out


# ── 인용 검증 ─────────────────────────────────
def check_citations(db: Database, text: str) -> list[dict]:
    """보고서 문장의 「법령」 제N조 인용이 저장된 최신 판에 실제로 있는지 확인한다.

    조문의 존재와 제목까지만 확인한다. 내용이 인용 취지와 맞는지는 사람이 판단한다.
    """
    refs: list[tuple[str, str]] = []
    for m in _CITE.finditer(text):
        law, pos = re.sub(r"\s+", " ", m[1]).strip(), m.end()
        law = ALIASES.get(law, law)
        refs.append((law, article_label(m[2], m[3])))
        while f := _FOLLOW.match(text, pos):       # "제84조제1항 및 제85조"
            refs.append((law, article_label(f[1], f[2])))
            pos = f.end()
    out = []
    for law, art in dict.fromkeys(refs):
        versions = law_versions(db, law)
        if not versions:
            out.append({"법령": law, "조문": art, "결과": "미등록", "제목": "", "시행일": ""})
            continue
        hit = _articles(db, versions[0]["id"]).get(art)
        out.append({"법령": law, "조문": art, "결과": "확인" if hit else "조문 없음",
                    "제목": hit["title"] if hit else "", "시행일": versions[0]["effective"]})
    return out


# ── 산출 ─────────────────────────────────────
def export_review(db: Database, path: Path, picks: list[tuple[str, str]], kind: str, area: float,
                  units: float | None = None) -> dict:
    """법령검토서(엑셀): ①이행절차 ②조문 검토표 ③개정 대비표."""
    screening = rules.screen(kind, area, units)
    wb = Workbook()
    ws = wb.active
    ws.title = "이행절차"
    r = xl.title(ws, "규모별 이행절차 스크리닝", f"{kind} · 사업면적 {area:,.0f}㎡ · 기준 대조일 {rules.load()['checked_on']}"
                                              " · 최종 대상 여부는 관할기관 협의로 확정")
    cols = ["절차", "판정", "기준", "계획", "시기", "근거", "유의사항"]
    xl.header(ws, r, cols)
    for i, row in enumerate(screening, r + 1):
        for j, c in enumerate(cols, 1):
            xl.put(ws, i, j, row[c], wrap=True)
    xl.widths(ws, [24, 11, 24, 14, 24, 36, 52])
    xl.page(ws, repeat_row=r)

    ws = wb.create_sheet("조문검토")
    r = xl.title(ws, "관련 조문 검토표", "조문은 저장된 최신 판 원문이다. 노란 칸(적용 여부·검토의견)은 담당자가 작성한다.")
    cols = ["법령", "조문", "제목", "시행일", "조문 내용", "적용 여부", "검토의견"]
    xl.header(ws, r, cols)
    missing = []
    for law, art in picks:
        v = law_versions(db, law)
        a = _articles(db, v[0]["id"]).get(art) if v else None
        if not a:
            missing.append(f"{law} {art}")
            continue
        r += 1
        for j, val in enumerate([law, art, a["title"], v[0]["effective"], a["body"]], 1):
            xl.put(ws, r, j, val, wrap=True)
        xl.put(ws, r, 6, None, kind="input")
        xl.put(ws, r, 7, None, kind="input", wrap=True)
    xl.widths(ws, [26, 11, 24, 12, 80, 11, 40])
    xl.page(ws, repeat_row=4)

    ws = wb.create_sheet("개정대비")
    r = xl.title(ws, "저장된 직전 판과의 비교", "변경 표시: [-삭제-] {+추가+} · 개정이력 표기와 띄어쓰기만 바뀐 조문은 제외")
    cols = ["법령", "시행일(전→후)", "조문", "구분", "개정 전", "개정 후", "변경 표시"]
    xl.header(ws, r, cols)
    for law in dict.fromkeys(p[0] for p in picks):
        v = law_versions(db, law)
        if len(v) < 2:
            continue
        for d in diff_versions(db, v[1]["id"], v[0]["id"]):
            r += 1
            for j, val in enumerate([law, f"{v[1]['effective']}→{v[0]['effective']}", d["조문"], d["구분"],
                                     d["개정 전"], d["개정 후"], d["변경 표시"]], 1):
                xl.put(ws, r, j, val, wrap=True)
    xl.widths(ws, [24, 20, 11, 9, 50, 50, 60])
    xl.page(ws, repeat_row=4)
    wb.save(path)
    return {"screening": screening, "missing": missing, "path": path}


def run(db: Database, project_id: int, out: Path, kind: str, area: float, units: float | None = None,
        picks: list[tuple[str, str]] = ()) -> dict:
    res = export_review(db, out / "1_법령검토서.xlsx", list(picks), kind, area, units)
    hit = [s["절차"] for s in res["screening"] if s["판정"] == "대상"]
    db.save_run(project_id, "law", {"kind": kind, "area": area, "units": units, "picks": list(picks)},
                metrics=[{"key": "law.required", "label": "규모 기준 해당 절차", "value": len(hit), "unit": "건",
                          "text": ", ".join(hit), "source": "규모별 이행절차 스크리닝"}],
                tables={"screening": res["screening"]})
    return res
