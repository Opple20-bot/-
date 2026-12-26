"""명령줄 화면."""
from __future__ import annotations

import argparse
import os
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from . import __version__, catalog, report, sitesearch
from .collect import eum, gosi, law
from .collect.http import Client, FetchError, filename
from .db import connect, log
from .regions import SiteError, parse_site
from .store import NotADocument, Store


def _project(con, name):
    p = con.execute("SELECT * FROM project WHERE name=?", (name,)).fetchone()
    if not p:
        names = [r[0] for r in con.execute("SELECT name FROM project")]
        raise SystemExit(f"용역 '{name}'이(가) 없습니다. 먼저 site 명령을 실행하세요. 등록된 용역: {', '.join(names) or '없음'}")
    return p


def _plan(con, pid):
    p = con.execute("SELECT * FROM plan WHERE plan_id=?", (pid,)).fetchone()
    if not p:
        raise SystemExit(f"계획 번호 {pid}이(가) 없습니다. list 명령으로 번호를 확인하세요.")
    return p


def _print_slots(slots):
    for s in slots:
        t = s.type
        print(f"[{t['level']}·{t['priority']}] {t['name']} — {s.state}")
        for p in s.plans:
            print(f"    #{p['plan_id']} {p['title']} ({p['status']}, 원문 {p['docs']}건) · {p['why']}\n       {' / '.join(p['currency'])}")


def cmd_site(a, con, store):
    pid, site, slots = sitesearch.save_project(con, a.name, a.site, a.keyword or [], a.as_of)
    print(f"용역 '{a.name}': {site.unit.name} (현재 {site.unit.sido}, 검색에 쓰는 시·도명 {', '.join(site.unit.sidos)})"
          f"{' · ' + ', '.join(site.districts) if site.districts else ''}")
    _print_slots(slots)
    if con.execute("SELECT 1 FROM gosi LIMIT 1").fetchone():
        print("\n최근 고시(도시·군관리계획 등):")
        for g in sitesearch.search_gosi(con, [site.unit.aliases[0]] + site.keywords[:1], limit=15):
            print(f"  {g['notice_date']} {g['notice_no']} {g['title']}\n    {g['url']}")


def cmd_list(a, con, store):
    q, args = "SELECT p.*, t.name tname, (SELECT COUNT(*) FROM document d WHERE d.plan_id=p.plan_id) docs FROM plan p LEFT JOIN plan_type t USING(type_id)", []
    if a.word:
        q += " WHERE " + " AND ".join("p.title LIKE ?" for _ in a.word)
        args = [f"%{w}%" for w in a.word]
    for p in con.execute(q + " ORDER BY p.type_id, p.title", args):
        print(f"#{p['plan_id']} [{p['tname'] or '유형 미분류'}] {p['title']} · {p['status']} · 문서 {p['docs']}건")


def cmd_collect_eum(a, con, store):
    c = Client(delay=a.delay, tries=a.tries)
    if a.index:
        print(f"목록 {eum.sync_index(con, c, a.max_pages)}건을 대장에 반영했습니다.")
    if a.project:
        p = _project(con, a.project)
        sitesearch.save_project(con, p["name"], p["site"], (p["keywords"] or "").split(","), date.fromisoformat(p["as_of"]))
        ids = [r[0] for r in con.execute("SELECT plan_id FROM project_plan JOIN plan USING(plan_id) WHERE project_id=? AND source_id='S04'", (p["project_id"],))]
    else:
        ids = a.plan or []
    if not ids and not a.index:
        print("받을 계획이 없습니다. --index로 목록을 먼저 갱신하세요.")
    failed = 0
    for i in ids:
        p = _plan(con, i)
        if p["source_id"] != "S04":
            print(f"#{i}은(는) 토지이음 게시글이 아닙니다.")
            continue
        print(p["title"])
        try:
            eum.fetch_plan(con, store, c, p)
        except FetchError as e:
            log(con, p["page_url"], "실패", str(e))
            print(f"  ✗ {e}")
            failed += 1
    return int(failed > 0)


def cmd_collect_law(a, con, store):
    c = Client(delay=1.0)
    items = law.search(c, a.query, a.target, a.pages)
    for i in items:
        print(f"{i['id']}  {i['kind']} {i['title']} ({i['org']} 제{i['no']}호, {i['date']}) {i['state']}")
    if a.save:
        if a.target != "admrul":
            raise SystemExit("원문 저장은 행정규칙(admrul)만 지원합니다.")
        for i in [i for i in items if i["id"] in a.save]:
            print(f"{i['title']}: {law.fetch_admrul(con, store, c, i)}개 파일 보존")


def _target_plan(a, con, name):
    if a.plan:
        return _plan(con, a.plan)["plan_id"]
    title = a.title or (Path(name).stem if a.from_name else None)
    return catalog.register(con, title, page_url=a.page or "", type_id=a.type or "", source_id=a.source or "") if title else None


def cmd_collect_url(a, con, store):
    r = Client(delay=a.delay, tries=a.tries).get(a.url)
    name = filename(r)
    from .store import sniff
    sniff(r.content, name)  # 문서가 아니면 대장에 빈 계획을 만들지 않는다
    doc, new = store.add(r.content, name=name, source_url=a.url, method="주소 지정", plan_id=_target_plan(a, con, name),
                         page_url=a.page or "", http_status=r.status_code, last_modified=r.headers.get("Last-Modified", ""))
    print(f"문서 {doc} {'보존' if new else '이미 있음'}: {name}")


def cmd_add(a, con, store):
    if urlsplit(a.url).scheme not in ("http", "https") and not a.url.startswith("오프라인:"):
        raise SystemExit("--url에는 내려받은 웹 주소를 적으세요. 웹에서 받지 않은 자료는 '오프라인: 여수시 도시계획과 제공(2026-12-20)'처럼 적습니다.")
    bad = 0
    for f in a.file:
        f = Path(f)
        try:
            data = f.read_bytes()
            from .store import sniff
            sniff(data, f.name)
            doc, new = store.add(data, name=f.name, source_url=a.url, method="수동 등록", plan_id=_target_plan(a, con, f.name), page_url=a.page or "")
            print(f"문서 {doc} {'보존' if new else '이미 있음'}: {f.name}")
        except (OSError, NotADocument) as e:
            print(f"✗ {f}: {e}")
            bad += 1
    return int(bad > 0)


def cmd_set(a, con, store):
    _plan(con, a.plan)
    f = {k: getattr(a, k) for k in ("type_id", "title", "authority", "established_on", "notice_no", "start_year", "target_year", "status", "status_basis", "source_id", "page_url", "note")
         if getattr(a, k) is not None}
    if f.get("status") == "확정" and not (f.get("status_basis") or a.status_basis):
        raise SystemExit("확정으로 바꾸려면 --status-basis에 근거(고시번호, 관보 등)를 적으세요.")
    if f:
        con.execute(f"UPDATE plan SET {','.join(k + '=?' for k in f)} WHERE plan_id=?", (*f.values(), a.plan))
    if a.region:
        con.execute("DELETE FROM plan_region WHERE plan_id=?", (a.plan,))
        for r in a.region:
            u = parse_site(r).unit
            con.execute("INSERT OR REPLACE INTO plan_region VALUES(?,?,?,'확인')", (a.plan, u.sido, u.name))
    con.commit()
    print(dict(_plan(con, a.plan)))


def cmd_gosi(a, con, store):
    if a.action == "import":
        print(f"고시목록 {gosi.load(con, Path(a.arg[0])):,}건을 넣었습니다.")
    else:
        for g in sitesearch.search_gosi(con, a.arg, a.since or "", a.limit):
            print(f"{g['notice_date']} {g['notice_no']} {g['title']}\n  {g['url']}")


def cmd_extract(a, con, store):
    from .extract import run
    s = run(con, store, a.doc, a.ocr, a.force)
    print(f"추출 완료 {s['완료']}건, 실패 {s['실패']}건")
    return int(s["실패"] > 0)


def cmd_analyze(a, con, store):
    from .analyze import conflict, rules
    p = _project(con, a.project)
    sitesearch.save_project(con, p["name"], p["site"], (p["keywords"] or "").split(","), date.fromisoformat(p["as_of"]))
    ids = [r[0] for r in con.execute("SELECT doc_id FROM document JOIN project_plan USING(plan_id) WHERE project_id=? AND extract_status='완료'", (p["project_id"],))]
    n = rules.run(con, ids, [k for k in (p["keywords"] or "").split(",") if k])
    m = conflict.run(con, _project(con, a.project))
    print(f"문서 {len(ids)}건에서 근거 문장 {n}건, 검토항목 {m}건을 찾았습니다.")
    if not ids:
        print("원문이 없습니다. collect 또는 add 후 extract를 실행하세요.")


def cmd_ai(a, con, store):
    from .analyze import ai
    p = _project(con, a.project)
    try:
        if a.action == "estimate":
            tot = 0
            for d, g, skip, chars in ai.estimate(con, p, a.all_pages, a.chunk):
                tot += chars
                print(f"{d['title']} / {d['orig_name']}: 보낼 쪽 {sum(map(len, g))}, 보내지 않는 쪽 {skip}, 호출 {len(g)}회, {chars:,}자")
            print(f"합계 {tot:,}자. 한글 1자를 1~1.5토큰으로 가정하면 입력만 약 ${tot * ai.PRICE_IN / 1e6:.2f}~{tot * 1.5 * ai.PRICE_IN / 1e6:.2f} (출력 별도, {ai.MODEL})")
        elif a.action == "run":
            ai.run(con, p, max_usd=a.max_usd, all_pages=a.all_pages, size=a.chunk)
        elif a.action == "export":
            fs = ai.export(con, p, store.root / "ai_프롬프트" / p["name"], a.all_pages, a.chunk)
            print(f"{len(fs)}개 파일을 만들었습니다: {store.root / 'ai_프롬프트' / p['name']}")
        else:
            text = Path(a.file).read_text(encoding="utf-8-sig")
            if a.doc:
                ok, bad = ai.save_items(con, a.doc, ai.load_json(text, ai.Items).items, "AI(수동)")
                print(f"채택 {ok}, 인용 불일치로 폐기 {bad}")
            else:
                ok, bad = ai.save_synthesis(con, p, ai.load_json(text, ai.Synthesis), "AI(수동)")
                print(f"종합 채택 {ok}, 근거 부족으로 폐기 {bad}")
    except ai.AIError as e:
        print(f"✗ {e}")
        return 1


def cmd_decide(a, con, store):
    n = con.execute("UPDATE review_item SET decision=? WHERE item_id=?", (a.text, a.item)).rowcount
    con.commit()
    print("저장했습니다." if n else "그 번호의 항목이 없습니다.")
    return int(not n)


def cmd_report(a, con, store):
    p = _project(con, a.project)
    for f in report.build(con, p, parse_site(p["site"]), store.root / "보고서"):
        print(f)


def cmd_verify(a, con, store):
    bad = store.verify()
    n = con.execute("SELECT COUNT(*) FROM blob").fetchone()[0]
    print("\n".join(bad) if bad else f"원본 {n}건의 SHA-256이 모두 일치합니다.")
    return int(bool(bad))


def cmd_sources(a, con, store):
    for s in con.execute("SELECT * FROM source"):
        print(f"[{s['collect_class']}] {s['name']} — {s['covers']}\n    {s['url']}\n    경로: {s['route']} · 인증: {s['auth']} · 확인: {s['verified']}({s['checked_on']})\n    유의: {s['caution']}")


def parser():
    p = argparse.ArgumentParser(prog="planreview", description="상위계획·관련계획 원문 수집·검토")
    p.add_argument("--home", type=Path, default=Path(os.environ.get("PLANREVIEW_HOME", "plan-data")), help="자료 저장 폴더(기본 plan-data)")
    p.add_argument("--version", action="version", version=__version__)
    sub = p.add_subparsers(dest="cmd", required=True)

    def cmd(name, fn, help):
        s = sub.add_parser(name, help=help)
        s.set_defaults(fn=fn)
        return s
    s = cmd("site", cmd_site, "대상지를 넣어 관련 계획 찾기")
    s.add_argument("name", help="용역 이름")
    s.add_argument("site", help="예: '전남 여수시 덕충동'")
    s.add_argument("-k", "--keyword", action="append", help="원문에서 찾을 대상지 관련어(여러 번 가능)")
    s.add_argument("--as-of", type=date.fromisoformat, help="검토 기준일 YYYY-MM-DD")
    s = cmd("list", cmd_list, "계획 대장 보기")
    s.add_argument("word", nargs="*")
    cmd("sources", cmd_sources, "수집처와 자동·수동 구분 보기")

    def net(s):
        s.add_argument("--delay", type=float, default=2.0, help="같은 서버 요청 간격(초)")
        s.add_argument("--tries", type=int, default=5)
    s = cmd("collect-eum", cmd_collect_eum, "토지이음 도시·군기본계획 수집")
    s.add_argument("--index", action="store_true", help="전국 목록 갱신")
    s.add_argument("--max-pages", type=int)
    s.add_argument("--project", help="이 용역에 해당하는 계획의 원문 받기")
    s.add_argument("--plan", type=int, action="append", help="계획 번호로 원문 받기")
    net(s)
    s = cmd("collect-law", cmd_collect_law, "법제처 행정규칙·자치법규 검색·보존")
    s.add_argument("query")
    s.add_argument("--target", choices=["admrul", "ordin"], default="admrul")
    s.add_argument("--pages", type=int, default=1)
    s.add_argument("--save", action="append", help="원문을 보존할 일련번호")

    def meta(s):
        s.add_argument("--plan", type=int, help="연결할 계획 번호")
        s.add_argument("--title", help="새 계획명")
        s.add_argument("--from-name", action="store_true", help="파일 이름을 계획명으로 사용")
        s.add_argument("--type", help="계획유형 번호(예: L01)")
        s.add_argument("--source", help="수집처 번호(예: S07)")
        s.add_argument("--page", help="게시글 주소")
    s = cmd("collect-url", cmd_collect_url, "파일 주소로 원문 받기")
    s.add_argument("url")
    meta(s)
    net(s)
    s = cmd("add", cmd_add, "직접 받은 파일 등록")
    s.add_argument("file", nargs="+")
    s.add_argument("--url", required=True, help="출처 주소(필수)")
    meta(s)
    s = cmd("set", cmd_set, "계획 정보 고치기")
    s.add_argument("plan", type=int)
    for o in ("type-id", "title", "authority", "established-on", "notice-no", "status-basis", "source-id", "page-url", "note"):
        s.add_argument("--" + o)
    s.add_argument("--status", choices=["확정", "안", "수립중", "폐지", "미확인"])
    s.add_argument("--start-year", type=int)
    s.add_argument("--target-year", type=int)
    s.add_argument("--region", action="append", help="적용지역(여러 번 가능). 예: '전남 여수시'")
    s = cmd("gosi", cmd_gosi, "토지이음 고시목록 CSV 넣기·검색")
    s.add_argument("action", choices=["import", "search"])
    s.add_argument("arg", nargs="+")
    s.add_argument("--since")
    s.add_argument("--limit", type=int, default=50)
    s = cmd("extract", cmd_extract, "원문 텍스트 추출")
    s.add_argument("--doc", type=int)
    s.add_argument("--ocr", action="store_true", help="스캔·글꼴 깨진 쪽을 Tesseract로 읽기")
    s.add_argument("--force", action="store_true", help="이미 추출한 문서도 다시")
    s = cmd("analyze", cmd_analyze, "규칙 기반 분석(무료)")
    s.add_argument("project")
    s = cmd("ai", cmd_ai, "Claude 분석(선택)")
    s.add_argument("action", choices=["estimate", "run", "export", "import"])
    s.add_argument("project")
    s.add_argument("file", nargs="?", help="import할 JSON 파일")
    s.add_argument("--doc", type=int, help="import 대상 문서 번호(없으면 종합 결과)")
    s.add_argument("--all-pages", action="store_true", help="핵심어가 없는 쪽도 보내기")
    s.add_argument("--chunk", type=int, default=60000, help="한 번에 보내는 글자 수")
    s.add_argument("--max-usd", type=float, default=5.0, help="이번 실행의 비용 한도")
    s = cmd("decide", cmd_decide, "검토항목에 판단 적기")
    s.add_argument("item", type=int)
    s.add_argument("text")
    s = cmd("report", cmd_report, "검토서(MD)·검토대장(XLSX) 만들기")
    s.add_argument("project")
    cmd("verify", cmd_verify, "원본이 받은 그대로인지 확인")
    return p


def main(argv=None) -> int:
    for st in (sys.stdout, sys.stderr):  # 윈도우 콘솔·파일 출력에서 한글이 깨지거나 멈추지 않게
        if hasattr(st, "reconfigure"):
            st.reconfigure(encoding="utf-8", errors="replace")
    a = parser().parse_args(argv)
    fresh = not (a.home / "plans.db").exists()
    con = connect(a.home / "plans.db")
    try:
        if fresh:
            catalog.seed(con)
        if a.cmd == "ai" and a.action == "import" and not a.file:
            raise SystemExit("import할 JSON 파일을 적으세요.")
        return a.fn(a, con, Store(a.home, con)) or 0
    except (SiteError, FetchError, NotADocument, ValueError) as e:
        print(f"✗ {e}", file=sys.stderr)
        return 1
    finally:
        con.close()
