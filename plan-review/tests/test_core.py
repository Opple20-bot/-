"""시험 자료(fixtures)는 모두 이 시험을 위해 만든 합성문서이며 실제 계획이 아니다."""
import io
import json
import zipfile
from datetime import date

import pytest
import requests
from conftest import FX

from planreview import catalog, cli
from planreview.analyze import ai, conflict, quote, rules
from planreview.collect import eum, gosi
from planreview.collect.http import Client, FetchError, filename
from planreview.db import read_csv, upsert_plan
from planreview.extract import extract, run as run_extract
from planreview.regions import SiteError, match_title, parse_site
from planreview.sitesearch import save_project, search, search_gosi
from planreview.store import NotADocument, sniff


# ── 지역 ──
@pytest.mark.parametrize("text,unit", [
    ("전남 여수시 덕충동", "여수시"), ("전남광주통합특별시 여수시", "여수시"), ("광주 광산구 수완동", "광주광역시"),
    ("경기 광주시 역동", "광주시"), ("경기 광주", "광주시"), ("인천 중구 운서동", "인천광역시"), ("인천 영종구", "인천광역시"),
    ("수원시장안구 파장동", "수원시"), ("강원도 고성군", "고성군"), ("대구 군위군", "대구광역시"), ("세종시", "세종특별자치시"), ("서울", "서울특별시")])
def test_parse_site(text, unit):
    assert parse_site(text).unit.name == unit


@pytest.mark.parametrize("text", ["광주시", "고성군", "중구", "없는곳", " "])
def test_ambiguous_site_is_refused(text):
    with pytest.raises(SiteError):
        parse_site(text)


def test_old_province_name_is_searched():
    assert "전라남도" in parse_site("여수시").unit.sidos
    assert "전라남도" not in parse_site("광주광역시").unit.sidos


def test_match_title():
    assert match_title("2030 광주 도시기본계획")[0][2] == "모호"
    assert match_title("제4차 전라남도 종합계획") == [("전남광주통합특별시", "(전라남도)", "확인")]
    assert match_title("남양주시 경관계획") == [("경기도", "남양주시", "확인")]


# ── 기준표 ──
def test_reference_tables_are_consistent():
    types = {r["type_id"]: r for r in read_csv("plan_types.csv")}
    sources = {r["source_id"] for r in read_csv("sources.csv")}
    assert set(catalog._ORDER) == set(types)
    for t in types.values():
        assert set(t["source_ids"].split(";")) <= sources
        assert t["statutory"] == "비법정" or (t["law"] and t["article"] and t["effective"])
    for r in read_csv("relations.csv"):
        assert r["lower_type"] in types and r["upper_type"] in types and r["law"] and r["article"] and r["effective"]


@pytest.mark.parametrize("title,tid", [
    ("제5차 국토종합계획(2020~2040)", "N01"), ("남해안권 발전종합계획 변경(2019~2026)", "R09"), ("2040년 순천 도시기본계획", "L01"), ("2030 여수시 도시·주거환경정비기본계획", "L06"),
    ("2025년 여수도시관리계획 재정비", "L03"), ("전라남도 환경계획", "R05"), ("여수시 환경계획", "L12"), ("인천광역시 탄소중립 녹색성장 기본계획", "R06"),
    ("2040 여수시 중장기 종합발전계획", "L05"), ("전남광주통합특별시 통합 공간계획", "R03")])
def test_classify(title, tid):
    assert catalog.classify(title) == tid


# ── 원본 보존 ──
def test_store_keeps_bytes_and_detects_change(env):
    con, st, home = env
    data = (FX / "합성_발전계획.pdf").read_bytes()
    a, new = st.add(data, name="a.pdf", source_url="https://x.go.kr/a.pdf", method="t")
    assert new and st.add(data, name="a.pdf", source_url="https://x.go.kr/a.pdf", method="t") == (a, False)
    p = st.path(con.execute("SELECT sha256 FROM document").fetchone()[0])
    assert p.read_bytes() == data and st.verify() == []
    p.chmod(0o644)
    p.write_bytes(data + b"x")
    assert "변조" in st.verify()[0]


def test_html_error_page_is_not_saved_as_document():
    with pytest.raises(NotADocument):
        sniff(b"<!DOCTYPE html><html>login</html>", "plan.pdf")
    with pytest.raises(NotADocument):
        sniff(b"garbage", "plan.pdf")


def test_zip_members_with_cp949_names(env):
    con, st, _ = env
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("X" * 6 + ".pdf", (FX / "합성_발전계획.pdf").read_bytes())
        z.writestr("readme.exe", b"MZ")
    raw = b.getvalue().replace(b"XXXXXX", "보고서".encode("cp949"))
    st.add(raw, name="묶음.zip", source_url="https://x.go.kr/z", method="t")
    names = [r[0] for r in con.execute("SELECT orig_name FROM document ORDER BY doc_id")]
    assert names == ["묶음.zip", "보고서.pdf"]
    assert "readme.exe" in con.execute("SELECT extract_note FROM document").fetchone()[0]


# ── 추출 ──
@pytest.mark.parametrize("ext", ["hwp", "hwpx"])
def test_hangul_text_and_table(ext):
    kind, pages = extract(FX / f"합성_기본계획.{ext}", ext)
    assert kind == "구역·문단" and "계획인구 | 27만 명 | 28만 명" in pages[0].text and "1도심 2부도심 3지역중심" in pages[0].text


def test_pdf_pages():
    kind, pages = extract(FX / "합성_발전계획.pdf", "pdf")
    assert kind == "쪽" and len(pages) == 2 and "박람회장" in pages[1].text and not pages[0].flag


def test_broken_file_is_reported_not_fatal(env):
    con, st, _ = env
    st.add(b"%PDF-1.7 broken", name="b.pdf", source_url="u", method="t")
    st.add((FX / "합성_발전계획.pdf").read_bytes(), name="a.pdf", source_url="u", method="t")
    assert run_extract(con, st, echo=lambda *_: None) == {"완료": 1, "실패": 1}


# ── 수집 ──
LIST = """<table><tbody><tr><td>1</td><td><a href="pdBoardDet.jsp?bd_type=3&seq=323&gbn=I&subType=C&pageNo=">2040년 순천 도시기본계획</a></td>
<td></td><td><img alt="첨부" src="a.png"></td><td>2026-03-24</td></tr></tbody></table>
<a href="/web/in/pd/pdBoardList.jsp?listSize=10&pageNo=21&subType=C">끝</a>""".encode("cp949")
DET = """<a href="/web/ac/DownloadBig.jsp;jsessionid=AbC.x5?filename=2040%BC%F8%C3%B5.pdf&filepath=%2F2026">2040순천.pdf</a>
<a href="https://evil.example/a.pdf">a.pdf</a><a href="#" onclick="fn('1')">부록.hwp</a>""".encode("cp949")


def test_eum_parsers():
    rows, last = eum.parse_list(LIST)
    assert last == 21 and rows[0]["seq"] == "323" and rows[0]["posted_on"] == "2026-03-24" and rows[0]["attached"]
    direct, manual = eum.parse_attachments(DET, eum.BASE + "pdBoardDet.jsp")
    assert direct == [("2040순천.pdf", "https://www.eum.go.kr/web/ac/DownloadBig.jsp?filename=2040%BC%F8%C3%B5.pdf&filepath=%2F2026")]
    assert manual == ["부록.hwp"]


class FakeSession:
    def __init__(self, replies):
        self.replies, self.headers, self.calls = replies, {}, []

    def get(self, url, **kw):
        self.calls.append(url)
        r = self.replies[url]
        r = r.pop(0) if isinstance(r, list) else r
        if isinstance(r, Exception):
            raise r
        out = requests.Response()
        out.status_code, out._content, h = r
        out.headers.update(h)
        out.url = url
        return out


def _client(replies, **k):
    return Client(delay=0, sleep=lambda s: None, session=FakeSession(replies), **k)


def test_client_retries_and_respects_robots():
    c = _client({"https://a.kr/robots.txt": (200, b"User-agent: *\nDisallow: /no", {}), "https://a.kr/f": [requests.ConnectionError(), (503, b"", {}), (200, b"o", {"Content-Length": "2"}), (200, b"ok", {"Content-Length": "2"})]})
    assert c.get("https://a.kr/f").content == b"ok"
    with pytest.raises(FetchError, match="robots"):
        c.get("https://a.kr/no/x")


def test_filename_in_raw_korean_bytes():
    for enc in ("utf-8", "cp949"):
        c = _client({"https://a.kr/f": (200, b"", {"Content-Disposition": 'attachment; filename="' + "여수계획.hwp".encode(enc).decode("latin-1") + '"'})})
        assert filename(c.get("https://a.kr/f", robots=False)) == "여수계획.hwp"


def test_gosi(env):
    con, _, home = env
    f = home / "g.csv"
    f.write_bytes("고시번호,고시일,접속링크주소,고시명\n여수시 고시 제1호,20250102,https://e/1,여수 도시관리계획 결정(변경)\n".encode("cp949"))
    assert gosi.load(con, f) == 1
    assert search_gosi(con, ["여수", "결정"])[0]["notice_date"] == "2025-01-02" and not search_gosi(con, ["%"])


# ── 최신성·검색 ──
def test_currency_flags(env):
    con, *_ = env
    a = catalog.register(con, "2030년 여수 도시기본계획", established_on="2015-01-01", status="확정")
    catalog.register(con, "2040년 여수 도시기본계획", status="안")
    msg = " ".join(catalog.currency(con, con.execute("SELECT * FROM plan WHERE plan_id=?", (a,)).fetchone(), date(2031, 1, 1)))
    assert "목표연도(2030) 경과" in msg and "5년 경과" in msg and "2040년 여수" in msg


def test_scope(env):
    con, *_ = env
    for t in ("제4차 전라남도 종합계획", "제4차 경상남도 종합계획", "2040년 순천 도시기본계획", "2035년 여수 도시기본계획", "광양만권 광역도시계획"):
        catalog.register(con, t)
    s = {x.type["type_id"]: x for x in search(con, parse_site("전남 여수시"))}
    assert [p["title"] for p in s["R01"].plans] == ["제4차 전라남도 종합계획"]
    assert [p["title"] for p in s["L01"].plans] == ["2035년 여수 도시기본계획"]
    assert "확인 필요" in s["R02"].plans[0]["why"] and "N02" not in s and "R03" in s
    assert "N02" in {x.type["type_id"] for x in search(con, parse_site("경기 수원시"))}


# ── 분석 ──
def test_seeded_regional_plans_reach_the_right_cities(env):
    con, *_ = env
    catalog.seed(con)
    why = lambda s: {p["title"]: p["why"] for x in search(con, parse_site(s)) for p in x.plans}
    assert "대상 시·군" in why("전남 여수시")["2025년 광양만권 광역도시계획(2006~2025)"]
    assert "확인 필요" in why("전남 여수시")["남해안권 발전종합계획 변경(2019~2026)"]
    assert not any("남해안권" in t or "광양만권" in t for t in why("서울"))


def test_population_needs_unit_and_year():
    f = rules.extract_page("(단위 : 만인)\n구분 | 2030년 | 2040년\n계획인구 | 27.5 | 28", [])
    assert [(x["year"], x["value"]) for x in f] == [(2030, 275000), (2040, 280000)]
    assert rules.extract_page("구분 | 2030년 | 2040년\n계획인구 | 27.5 | 28", []) == []
    assert rules.extract_page("2040년 계획인구는 285,000명으로 설정한다.", [])[0]["value"] == 285000


def test_table_header_year_is_not_attached_to_wrong_value():
    for t in ("구분 | 2030년 | 2040년\n계획인구 | 27만 명 | 28만 명", "구분 2030년 2040년\n계획인구 27만 명 28만 명"):
        assert [(x["year"], x["value"]) for x in rules.extract_page(t, []) if x["label"] == "계획인구"] == [(2030, 270000), (2040, 280000)]
    f = rules.extract_page("2030년과 2040년을 단계별로 구분하며 계획인구는 28만 명이다.", [])
    assert f[0]["value"] == 280000 and f[0]["year"] is None


def test_sections_about_other_plans_are_marked():
    st = [""] * 4
    a = rules.extract_page("5. 기정 도시기본계획의 평가\nŸ 목표연도 : 2030년", [], st)
    b = rules.extract_page("Ÿ 중심지 체계 : 1도심, 1부도심, 3지역 중심", [], st)  # 다음 쪽으로 이어짐
    c = rules.extract_page("2. 공간구조 구상\nŸ 중심지 체계 : 2도심 1부도심 5지역중심", [], st)
    assert a[0]["context"].startswith("5. 기정") and b[0]["context"] and b[0]["label"] == "1도심1부도심3지역중심"
    assert c[0]["context"] == "" and c[0]["label"] == "2도심1부도심5지역중심"


def test_population_in_prose():
    P = lambda t: [(x["year"], x["value"], bool(x["context"])) for x in rules.extract_page(t, []) if x["label"] == "계획인구"]
    assert P("당초 도시기본계획의 목표연도(2030년) 계획인구는 340,000인이며, 금회 목표연도(2040년) 계획인구는 40,000인이 감소한 300,000인으로 계획") == [(2030, 340000, True), (2040, 300000, False)]
    assert P("2017년부터 2021년까지 평균 83.6%로 2040년\n목표인구 300,000인 중 83.6%인 250,800인이 거주할 것으로 설정") == [(2040, 300000, False)]
    assert P("구분 단위 2021년 2030년 2040년\n계획인구 인 284,284 292,000 300,000")[-1] == (2040, 300000, False)


def test_ocr_reads_scanned_page(tmp_path):
    import shutil
    if not shutil.which("tesseract"):
        pytest.skip("Tesseract 없음")
    import pypdfium2
    doc = pypdfium2.PdfDocument(FX / "합성_발전계획.pdf")
    doc[0].render(scale=200 / 72).to_pil().convert("RGB").save(tmp_path / "s.pdf", resolution=200)
    assert extract(tmp_path / "s.pdf", "pdf")[1][0].flag == "OCR필요"
    assert "공간구조" in extract(tmp_path / "s.pdf", "pdf", True)[1][0].text


def _loaded(env):
    """같은 시에 대한 합성 기본계획(HWP)과 발전계획·환경계획(PDF)."""
    con, st, home = env
    base = upsert_plan(con, "2040년 여수 도시기본계획", type_id="L01", target_year=2040, status="확정", established_on="2025", regions=match_title("여수 도시기본계획"))
    env_ = upsert_plan(con, "여수시 환경계획", type_id="L12", target_year=2045, status="확정", established_on="2020", regions=match_title("여수시 환경계획"))
    st.add((FX / "합성_기본계획.hwp").read_bytes(), name="a.hwp", source_url="u1", method="t", plan_id=base)
    st.add((FX / "합성_발전계획.pdf").read_bytes(), name="b.pdf", source_url="u2", method="t", plan_id=env_)
    run_extract(con, st, echo=lambda *_: None)
    save_project(con, "시험", "전남 여수시", ["박람회장"], date(2026, 12, 26))
    rules.run(con, [1, 2], ["박람회장"])
    p = con.execute("SELECT * FROM project").fetchone()
    conflict.run(con, p)
    return con, st, p


def test_conflicts_have_legal_basis_and_quotes(env):
    con, st, p = _loaded(env)
    items = {(i["kind"], i["topic"]): i for i in con.execute("SELECT * FROM review_item")}
    pop = items["상충", "계획인구"]
    assert pop["grade"] == "상충 후보" and "31.0만 명 ↔ 28.0만 명" in pop["statement"] and "제4조제4항" in pop["basis"]
    assert items["상충", "공간구조"] and items["정합성", "목표연도"] and items["정합성", "수립시점"]
    for i in con.execute("SELECT * FROM finding"):
        assert quote.locate(con, i["doc_id"], i["quote"], i["page_no"]) == i["page_no"]


def test_rerun_keeps_ids_and_decisions(env):
    con, st, p = _loaded(env)
    ids = [r[0] for r in con.execute("SELECT finding_id FROM finding")]
    con.execute("UPDATE review_item SET decision='협의 필요' WHERE topic='계획인구'")
    n = con.execute("SELECT COUNT(*) FROM review_item").fetchone()[0]
    rules.run(con, [1, 2], ["박람회장"])
    conflict.run(con, p)
    assert ids == [r[0] for r in con.execute("SELECT finding_id FROM finding")]
    assert n == con.execute("SELECT COUNT(*) FROM review_item").fetchone()[0]
    assert con.execute("SELECT COUNT(*) FROM review_item WHERE decision='협의 필요'").fetchone()[0] == 1


# ── AI: 가짜 응답으로 검증 단계만 시험(실제 API 호출 아님) ──
def item(**k):
    return ai.Item(**{"category": "공간구조", "label": "x", "statement": "1도심 구조", "page": 9, "quote": "공간구조는 1도심 2부도심 3지역중심으로 설정한다.", **k})


def test_ai_quote_check(env):
    con, st, p = _loaded(env)
    ok, bad = ai.save_items(con, 1, [item(), item(quote="공간구조는 2도심 체계로 설정한다."), item(category="지표", statement="인구 99만 명")], "AI")
    assert (ok, bad) == (2, 1)
    r = con.execute("SELECT page_no, statement FROM finding WHERE method='AI' ORDER BY finding_id").fetchall()
    assert r[0]["page_no"] == 1 and "없는 수치 99" in r[1]["statement"]


def test_ai_synthesis_requires_known_evidence_from_two_plans(env):
    con, st, p = _loaded(env)
    a = con.execute("SELECT finding_id FROM finding WHERE doc_id=1 AND label='계획인구' AND year=2040").fetchone()[0]
    b = con.execute("SELECT finding_id FROM finding WHERE doc_id=2 AND label='계획인구'").fetchone()[0]
    C = lambda ids: ai.Conflict(topic="인구", statement="28만과 31만", finding_ids=ids, grade="차이")
    res = ai.Synthesis(conflicts=[C([a, b]), C([a]), C([a, 99999])], implications=[ai.Implication(topic="t", statement="협의", finding_ids=[])])
    assert ai.save_synthesis(con, p, res, "AI") == (1, 3)
    assert a in [f["finding_id"] for f in json.loads(ai.synth_input(con, p))["findings"]]


def test_ai_budget_stops_before_call():
    with pytest.raises(ai.AIError, match="비용 한도"):
        ai.Budget(0.1).check(1000)


# ── 명령줄 전체 흐름 ──
def test_cli_end_to_end(tmp_path, capsys):
    h = ["--home", str(tmp_path / "d")]
    assert cli.main([*h, "site", "박람회장", "전남 여수시 덕충동", "-k", "박람회장"]) == 0
    assert cli.main([*h, "add", str(FX / "합성_기본계획.hwpx"), "--url", "오프라인: 시험용", "--title", "2040년 여수 도시기본계획(시험용)"]) == 0
    assert cli.main([*h, "add", str(FX / "합성_발전계획.pdf"), "--url", "https://x.go.kr/b", "--title", "2040 여수시 환경계획(시험용)"]) == 0
    assert cli.main([*h, "extract"]) == 0 and cli.main([*h, "analyze", "박람회장"]) == 0
    assert cli.main([*h, "ai", "estimate", "박람회장"]) == 0 and cli.main([*h, "ai", "export", "박람회장"]) == 0
    assert cli.main([*h, "report", "박람회장"]) == 0 and cli.main([*h, "verify"]) == 0
    md = next((tmp_path / "d" / "보고서").glob("*.md")).read_text(encoding="utf-8")
    assert "계획인구 31.0만 명 ↔ 28.0만 명" in md and "https://x.go.kr/b" in md and "시사점은 비어 있음" in md
    from openpyxl import load_workbook
    assert load_workbook(next((tmp_path / "d" / "보고서").glob("*.xlsx"))).sheetnames[-1] == "원본대장"
    assert cli.main([*h, "add", str(FX / "합성_발전계획.pdf"), "--url", "https://x", "--title", "x"]) == 0
    with pytest.raises(SystemExit):
        cli.main([*h, "add", "x.pdf", "--url", "모름"])
    assert cli.main([*h, "site", "y", "광주시"]) == 1
