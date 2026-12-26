"""검토서(Markdown)와 검토대장(XLSX) 작성. 원문은 인용만 하고 출처·쪽을 붙인다."""
from __future__ import annotations

import json
import re
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .analyze.conflict import linked
from .sitesearch import query, search


def _md(s) -> str:
    return str(s if s is not None else "").replace("|", "／").replace("\n", " ").strip()


def _table(head, rows) -> str:
    if not rows:
        return "해당 없음\n"
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(_md(c) for c in r) + " |" for r in rows]) + "\n"


def _weight(q: str) -> int:
    return (3 * bool(re.search(r"(?:미래상|비전|기본\s*목표)\s*(?:은|는|인|:|“|‘)", q)) + 2 * bool(re.search(r"[“‘「][^”’」]{6,}[”’」]", q))
            - 4 * bool(re.search(r"회의|설문|응답|공모|토론|\d차|참고자료", q)))


def _cite(con, ids) -> list[str]:
    out = []
    for i in ids:
        r = con.execute("SELECT f.*, d.orig_name, COALESCE(p.title,'계획 미지정') title, g.locator FROM finding f JOIN document d USING(doc_id) "
                        "LEFT JOIN plan p ON p.plan_id=d.plan_id LEFT JOIN page g ON g.doc_id=f.doc_id AND g.page_no=f.page_no WHERE finding_id=?", (i,)).fetchone()
        out.append(f"「{r['title']}」 {r['locator']}: “{r['quote'][:180]}{'…' if len(r['quote']) > 180 else ''}” [F{i}]" if r
                   else f"[F{i}] 근거가 삭제됨 – 다시 분석 필요")
    return out


def build(con, project, site, out: Path) -> tuple[Path, Path]:
    from datetime import date
    out.mkdir(parents=True, exist_ok=True)
    pid = project["project_id"]
    slots = search(con, site, date.fromisoformat(project["as_of"]))
    items = con.execute("SELECT * FROM review_item WHERE project_id=? ORDER BY CASE kind WHEN '상충' THEN 0 WHEN '정합성' THEN 1 ELSE 2 END, grade, item_id", (pid,)).fetchall()
    finds = con.execute("SELECT f.*, p.title, g.locator, d.orig_name FROM finding f JOIN document d USING(doc_id) JOIN plan p ON p.plan_id=d.plan_id "
                        "JOIN project_plan x ON x.plan_id=p.plan_id JOIN page g ON g.doc_id=f.doc_id AND g.page_no=f.page_no WHERE x.project_id=? "
                        "ORDER BY f.category, f.label, p.title, f.page_no", (pid,)).fetchall()
    docs = con.execute("SELECT d.*, b.size, b.ext, p.title FROM document d JOIN blob b USING(sha256) JOIN plan p USING(plan_id) JOIN project_plan x USING(plan_id) "
                       "WHERE x.project_id=? ORDER BY p.title, d.doc_id", (pid,)).fetchall()
    pairs = linked(con, project)
    must = [s for s in slots if s.type["priority"] == "필수"]
    have = sum(s.state == "원문 확보" for s in must)
    bad_docs = [d for d in docs if d["extract_status"] in ("실패", "대기") or (d["ocr_needed"] or 0) > 0]
    n_ai = sum(i["method"] != "규칙" for i in items)

    L = [f"# {project['name']} 상위·관련계획 검토", "",
         f"- 대상지: {project['site']} (계획 수립단위: {site.unit.name}, 현재 소속: {site.unit.sido})",
         f"- 기준일: {project['as_of']}",
         f"- 필수 계획 {len(must)}종 중 원문 확보 {have}종, 상충 후보 {sum(i['grade'] == '상충 후보' for i in items)}건, 정합성 확인 {sum(i['kind'] == '정합성' for i in items)}건",
         f"- 분석 방식: 규칙 기반{' + AI(인용문 원문 대조)' if n_ai or any(f['method'] != '규칙' for f in finds) else '. AI 분석은 실행하지 않아 시사점은 비어 있음'}",
         "- 이 문서의 상충·정합성 항목은 검토 대상 후보이며 확정 판단이 아님. 인용 전 원문 해당 쪽을 확인할 것", ""]
    if have < len(must):
        L += ["> 원문이 없는 필수 계획: " + ", ".join(s.type["name"] for s in must if s.state != "원문 확보") + ". 아래 검토는 확보한 원문에 한정됨", ""]
    L += ["## 1. 계획별 확보 현황과 최신성", "", _table(
        ["구분", "계획유형", "중요도", "계획명", "관련 근거", "상태", "승인·고시일", "목표연도", "최신성 확인사항", "원문"],
        [(s.type["level"], s.type["name"], s.type["priority"], p["title"], p["why"], p["status"], p["established_on"] or "미입력", p["target_year"] or "미입력",
          "; ".join(p["currency"]), f"{p['docs']}건" if p["docs"] else "미수집") for s in slots for p in s.plans])]
    src = {r["source_id"]: r for r in con.execute("SELECT * FROM source")}
    L += ["## 2. 찾아야 할 계획", "", _table(
        ["구분", "계획유형", "중요도", "검색어", "수집처", "구분(자동/수동)", "유의사항"],
        [(s.type["level"], s.type["name"], s.type["priority"], query(s.type, site), ", ".join(src[i]["name"] for i in s.type["source_ids"].split(";")),
          "/".join(dict.fromkeys(src[i]["collect_class"] for i in s.type["source_ids"].split(";"))), s.type["note"]) for s in slots if not s.plans])]
    grouped: dict[tuple, list] = {}
    for lo, up, rels in pairs:
        for r in rels:
            grouped.setdefault((lo["title"], r["kind"], f"{r['law']} {r['article']} ({r['effective']})", r["summary"]), []).append(up["title"])
    L += ["## 3. 계획 간 위계와 근거", "", _table(
        ["하위계획", "상위계획", "관계", "근거조문(시행일)", "내용"],
        [(k[0], ", ".join(v), *k[1:]) for k, v in grouped.items()])]
    for n, (cat, head) in enumerate((("지표", "주요 지표"), ("개발방향", "주요 개발방향"), ("공간구조", "공간구조"), ("부문", "부문별 계획(산업·교통·환경)"), ("대상지", "대상지 언급"), ("제약", "규제·제약")), 1):
        sub = [f for f in finds if f["category"] == cat]
        if n == 1:
            L += ["## 4. 원문에서 뽑은 내용", ""]
        # 해당 계획 자체의 내용을 먼저, 개발방향은 미래상·비전을 직접 밝힌 문장을 먼저
        sub.sort(key=lambda f: (bool(f["context"]), -_weight(f["quote"]) if cat == "개발방향" else 0))
        cap = 20 if cat == "개발방향" else 40
        L += [f"### 4.{n} {head}", "", _table(["계획", "항목", "값·연도", "원문", "위치", "방식", "번호"],
              [(f["title"], f["label"] + (f" (제외: {f['context']})" if f["context"] else ""), "" if f["value"] is None else (f"{f['value']:.0f}년" if f["label"] == "목표연도" else f"{f['value']:,.10g}{f['unit'] or ''}" + (f" ({f['year']})" if f["year"] else " (연도 확인 필요)" if f["label"] == "계획인구" else "")),
                (f["statement"] + " / " if f["statement"] else "") + "“" + f["quote"][:220] + ("…" if len(f["quote"]) > 220 else "") + "”", f["locator"], f["method"], f"F{f['finding_id']}") for f in sub[:cap]])]
        if len(sub) > cap:
            L += [f"{len(sub)}건 중 {cap}건만 표시. 전체는 XLSX '도출결과' 참조", ""]
    for n, (kind, head) in enumerate((("상충", "5. 상충 후보"), ("정합성", "6. 정합성 확인항목"), ("시사점", "7. 정책적 시사점"))):
        L += [f"## {head}", ""]
        sub = [i for i in items if i["kind"] == kind]
        if not sub:
            L += ["AI 분석을 실행하지 않았거나 채택된 의견이 없음" if kind == "시사점" else "도출된 항목 없음. 원문 미확보·추출 실패로 비교하지 못한 경우도 포함됨", ""]
        for i in sub:
            L += [f"- **[{i['grade']}] {i['topic']}** {i['statement']} ({i['method']}, {i['decision']})"]
            if i["basis"]:
                L += [f"  - 관계 근거: {i['basis']}"]
            L += [f"  - {c}" for c in _cite(con, json.loads(i["finding_ids"] or "[]"))]
        L += [""]
    L += ["## 8. 원본 목록", "", _table(["계획", "파일", "형식", "크기", "출처", "받은 시각", "SHA-256", "추출"],
          [(d["title"], d["orig_name"], d["ext"], f"{d['size'] / 1e6:,.1f}MB", d["source_url"], d["retrieved_at"], d["sha256"], d["extract_status"] + (f"({d['extract_note']})" if d["extract_note"] else "")) for d in docs])]
    if bad_docs:
        L += ["> 추출이 끝나지 않았거나 글자를 신뢰할 수 없는 쪽이 있는 파일: " + ", ".join(d["orig_name"] for d in bad_docs), ""]
    slug = re.sub(r'[\\/:*?"<>|\s]+', "_", project["name"])
    md, xl = out / f"{slug}_검토서.md", out / f"{slug}_검토대장.xlsx"
    md.write_text("\n".join(L), encoding="utf-8")

    wb = Workbook()
    wb.remove(wb.active)

    def sheet(name, head, rows, widths):
        ws = wb.create_sheet(name)
        ws.append(head)
        for r in rows:
            # 원문이 '='로 시작해도 수식으로 실행되지 않게 문자로 넣는다
            ws.append([re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", c) if isinstance(c, str) else c for c in r])
        for row in ws.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value, str) and c.value.startswith("="):
                    c.data_type = "s"
                c.alignment = Alignment(wrap_text=True, vertical="top")
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="333F50")
        for n, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(n)].width = w
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
    sheet("계획목록", ["구분", "계획유형", "중요도", "계획명", "수립기관", "상태", "상태 근거", "승인·고시일", "고시번호", "시작연도", "목표연도", "최신성", "관련 근거", "원문 수", "게시 주소", "수집처", "근거법령"],
          [(s.type["level"], s.type["name"], s.type["priority"], p["title"], p["authority"], p["status"], p["status_basis"], p["established_on"], p["notice_no"], p["start_year"], p["target_year"],
            "; ".join(p["currency"]), p["why"], p["docs"], p["page_url"], src[p["source_id"]]["name"] if p["source_id"] else "", f"{s.type['law']} {s.type['article']}".strip())
           if p else (s.type["level"], s.type["name"], s.type["priority"], "(찾지 못함) 검색어: " + query(s.type, site), "", "", "", "", "", "", "", "", "", 0, "", ", ".join(src[i]["name"] for i in s.type["source_ids"].split(";")), f"{s.type['law']} {s.type['article']}".strip())
           for s in slots for p in (s.plans or [None])], [8, 22, 9, 36, 16, 9, 26, 13, 18, 9, 9, 34, 20, 8, 40, 26, 34])
    sheet("위계·연계", ["하위계획", "상위계획", "관계", "법령", "조문", "시행일", "내용"],
          [(lo["title"], up["title"], r["kind"], r["law"], r["article"], r["effective"], r["summary"]) for lo, up, rels in pairs for r in rels], [34, 34, 8, 34, 18, 12, 60])
    sheet("도출결과", ["번호", "분류", "항목", "값", "단위", "연도", "종전·타 계획 구간", "요약", "원문 인용", "계획", "파일", "위치", "방식"],
          [(f["finding_id"], f["category"], f["label"], f["value"], f["unit"], f["year"], f["context"], f["statement"], f["quote"], f["title"], f["orig_name"], f["locator"], f["method"]) for f in finds],
          [8, 10, 18, 12, 8, 8, 24, 40, 70, 30, 26, 18, 8])
    sheet("상충·정합성·시사점", ["번호", "구분", "주제", "등급", "내용", "관계 근거", "원문 근거", "방식", "검토자 판단"],
          [(i["item_id"], i["kind"], i["topic"], i["grade"], i["statement"], i["basis"], "\n".join(_cite(con, json.loads(i["finding_ids"] or "[]"))), i["method"], i["decision"]) for i in items],
          [8, 10, 16, 12, 60, 44, 80, 8, 14])
    sheet("원본대장", ["문서번호", "계획", "파일명", "형식", "바이트", "SHA-256", "출처 주소", "게시 주소", "받은 시각", "수집 방법", "추출 상태", "비고"],
          [(d["doc_id"], d["title"], d["orig_name"], d["ext"], d["size"], d["sha256"], d["source_url"], d["page_url"], d["retrieved_at"], d["method"], d["extract_status"], d["extract_note"]) for d in docs],
          [8, 30, 30, 8, 12, 68, 50, 50, 26, 18, 10, 30])
    wb.save(xl)
    return md, xl
