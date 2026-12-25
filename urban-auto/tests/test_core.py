import json
import math

import ezdxf
import geopandas as gpd
import openpyxl
import pandas as pd
import pytest
from pptx import Presentation
from shapely.geometry import Polygon, box

from urbanauto import cad, demo, llm, p1_law, p2_parcel, p3_landuse, p4_feasibility as p4, p5_report, project, rules
from urbanauto.config import Settings
from urbanauto.db import Database
from urbanauto.errors import ConfigError, InputError, ProviderError
from urbanauto.providers import LawClient, MolitClient, VWorldClient, http_get, parse_law_json

PNU = "4113110100100010000"


@pytest.fixture
def db(tmp_path):
    return Database(tmp_path / "t.db")


@pytest.fixture
def settings(tmp_path):
    return Settings(home=tmp_path, law_oc="oc", vworld_key="SECRETKEY", data_go_kr_key="dk")


# ── 가짜 HTTP ──
class Res:
    def __init__(self, body, status=200):
        self.status_code = status
        self.content = body if isinstance(body, bytes) else (json.dumps(body) if isinstance(body, dict) else body).encode()

    def json(self):
        return json.loads(self.content)


class Session:
    def __init__(self, *res):
        self.res, self.calls = list(res), []

    def get(self, url, params, timeout):
        self.calls.append((url, dict(params)))
        r = self.res.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


# ── P1 법령 ──
def law(version, arts):
    return {"name": "가나다법", "law_id": "1", "mst": version, "promulgated": version, "effective": version,
            "articles": [{"article": a, "title": t, "body": b} for a, t, b in arts]}


def test_law_parse_single_objects_and_chapter_rows():
    data = {"법령": {"조문": {"조문단위": [
        {"조문번호": "1", "조문여부": "전문", "조문내용": "제1장"},
        {"조문번호": "10", "조문가지번호": "2", "조문여부": "조문", "조문제목": "정의", "조문내용": "제10조의2(정의)",
         "항": {"항내용": "① 뜻", "호": {"호내용": "1. 가", "목": [{"목내용": "가. 나"}]}}}]}}}
    assert parse_law_json(data) == [{"article": "제10조의2", "title": "정의", "body": "제10조의2(정의)\n① 뜻\n1. 가\n가. 나"}]
    with pytest.raises(ProviderError):
        parse_law_json({"법령": {}})


def test_law_diff_ignores_history_marks_and_orders_branches(db):
    p1_law.store_law(db, law("20250101", [("제2조", "가", "같은 내용 <개정 2020.1.1>"), ("제10조", "나", "100퍼센트 이하"), ("제11조", "다", "삭제될 조")]))
    r = p1_law.store_law(db, law("20260101", [("제2조", "가", "같은  내용 <개정 2020.1.1, 2025.3.3>"), ("제10조", "나", "120퍼센트 이하"), ("제10조의2", "라", "새 조")]))
    assert r["new"] and not p1_law.store_law(db, law("20260101", [("제2조", "가", "x")]))["new"]
    v = p1_law.law_versions(db, "가나다법")
    d = p1_law.diff_versions(db, v[1]["id"], v[0]["id"])
    assert [(x["조문"], x["구분"]) for x in d] == [("제10조", "변경"), ("제10조의2", "신설"), ("제11조", "삭제")]
    assert "[-100퍼센트-]{+120퍼센트+}" in d[0]["변경 표시"]


def test_citations_follow_lists_and_flag_missing(db):
    p1_law.store_law(db, law("20260101", [("제10조", "나", "x"), ("제10조의2", "라", "y")]))
    out = p1_law.check_citations(db, "「가나다법」 제10조제1항 및 제10조의2, 제99조와 「없는법」 제3조에 따라")
    assert [(r["조문"], r["결과"]) for r in out] == [("제10조", "확인"), ("제10조의2", "확인"), ("제99조", "조문 없음"), ("제3조", "미등록")]


def test_law_client_requires_exact_name(settings):
    xml = "<LawSearch><law><법령명한글>도시개발법 시행령</법령명한글><법령ID>1</법령ID><법령일련번호>2</법령일련번호><시행일자>20260701</시행일자></law></LawSearch>"
    with pytest.raises(InputError):
        LawClient(settings, Session(Res(xml))).fetch("도시개발법")


# ── 법정 기준: 경계값 ──
@pytest.mark.parametrize("kind,area,expect", [
    ("도시개발", 250000, "대상"), ("도시개발", 249999, "근접"), ("도시개발", 224999, "기준미만"),
    ("정비", 300000, "대상"), ("산업단지", 150000, "대상")])
def test_eia_threshold(kind, area, expect):
    assert rules.screen(kind, area)[0]["판정"] == expect


@pytest.mark.parametrize("area,pop,expect", [
    (299999, 1000, 299999 * .05), (300000, 1000, 27000), (300000, 10000, 60000), (1000000, 0, 120000), (9999, 100, 0)])
def test_park_requirement_boundaries(area, pop, expect):
    assert rules.park_required("도시개발", area, pop, 0)["required"] == pytest.approx(expect)


def test_industrial_green_ratio_is_not_invented():
    assert rules.park_required("산업단지", 500000, 0, 0)["required"] is None


# ── P2 토지조서 ──
def gdf(rows, crs=5186):
    return gpd.GeoDataFrame(rows, crs=crs)


def boundary(*b):
    return gdf([{"geometry": box(*b)}])


def test_parcel_partial_full_sliver_and_applied_area():
    p = gdf([{"PNU": PNU, "JIBUN": "1대", "면적": 101, "geometry": box(0, 0, 10, 10)},
             {"PNU": PNU[:-8] + "00020000", "JIBUN": "2전", "면적": 200, "geometry": box(10, 0, 30, 10)},
             {"PNU": PNU[:-8] + "00030000", "JIBUN": "3임", "면적": 100, "geometry": box(-9.95, 0, 0.05, 10)}])
    r = p2_parcel.analyze(boundary(0, 0, 20, 10), p)
    d = r["parcels"]
    assert list(d["status"]) == ["전부", "일부"] and list(d["applied"]) == [101, 100]
    assert list(d["jimok"]) == ["대", "전"]
    assert any(c["구분"] == "경계 접촉" for c in r["checks"])


def test_parcel_gap_duplicate_and_bad_pnu_reported():
    p = gdf([{"PNU": PNU, "geometry": box(0, 0, 5, 10)}, {"PNU": PNU, "geometry": box(5, 0, 10, 10)}, {"PNU": "123", "geometry": box(10, 0, 15, 10)}])
    r = p2_parcel.analyze(boundary(0, 0, 20, 10), p)
    kinds = {c["구분"] for c in r["checks"]}
    assert {"PNU 중복", "PNU 형식", "지적 공백"} <= kinds
    assert r["summary"]["count"] == 2 and r["summary"]["gap"] == pytest.approx(50)


def test_parcel_rejects_wrong_crs_and_no_overlap():
    p = gdf([{"PNU": PNU, "geometry": box(0, 0, 10, 10)}])
    with pytest.raises(InputError, match="투영좌표계"):
        p2_parcel.analyze(boundary(0, 0, 1, 1), p, epsg=4326)
    with pytest.raises(InputError, match="좌표계"):
        p2_parcel.analyze(boundary(900, 900, 910, 910), p)


# ── DXF ──
def test_dxf_open_bowtie_arc_and_hole(tmp_path):
    doc = ezdxf.new()
    m = doc.modelspace()
    add = lambda pts, lay, close=True, **k: m.add_lwpolyline(pts, close=close, dxfattribs={"layer": lay}, **k)
    add([(0, 0), (100, 0), (100, 100), (0, 100)], "A")
    add([(10, 10), (20, 10), (20, 20), (10, 20)], "A")                       # 제척지
    add([(0, 0), (10, 0), (10, 10)], "OPEN", close=False)
    add([(0, 0), (10, 10), (10, 0), (0, 10)], "X")
    add([(0, 0, 0, 0, 1), (10, 0, 0, 0, 1)], "ARC")                          # bulge=1 두 개 = 지름 10 원
    f = tmp_path / "a.dxf"
    doc.saveas(f)
    layers, issues = cad.read_polygons(f)
    assert {i["구분"] for i in issues} >= {"미폐합", "자기교차"} and "OPEN" not in layers and "X" not in layers
    assert layers["ARC"][0].area == pytest.approx(math.pi * 25, rel=0.002)
    assert cad.layer_region(layers["A"], "A", issues).area == pytest.approx(9900)
    with pytest.raises(InputError, match="DWG"):
        cad.read_polygons(tmp_path / "a.dwg")


# ── P3 ──
def item(**k):
    return {"name": "A", "area": 10000, **k}


def test_landuse_units_and_far_check():
    r = p3_landuse.calculate("도시개발", 20000, [item(zone="제2종일반주거지역", far=251, gfa_per_unit=100, hh_size=2.5), item(name="B", area=9000, park=True)])
    assert r["summary"]["units"] == 251 and r["summary"]["population"] == 627.5
    j = {c["항목"]: c["판정"] for c in r["checks"]}
    assert j == {"면적 합계": "부적합", "공원·녹지 확보": "적합", "용적률(A)": "부적합"}


@pytest.mark.parametrize("bad", [item(gfa_per_unit=0, far=200), item(gfa_per_unit=100), item(units=10), item(area=-1)])
def test_landuse_rejects_incomplete_inputs(bad):
    with pytest.raises(InputError):
        p3_landuse.calculate("도시개발", 10000, [bad])


# ── P4 ──
def fs(**k):
    return {"base_year": 2027, "end_year": 2029, "discount_rate": 0.1,
            "revenues": [{"name": "매각", "amount": 242, "schedule": {2029: 1}}],
            "costs": [{"name": "용지비", "amount": 100, "schedule": {2027: 1}}], **k}


def test_npv_irr_known_values():
    s = p4.calculate(fs())["summary"]
    assert s["npv"] == pytest.approx(100) and s["pi"] == pytest.approx(2) and s["breakeven"] == pytest.approx(-0.5)
    assert s["irr"] == pytest.approx(math.sqrt(2.42) - 1) and s["payback"] == 2029 and s["peak"] == 100
    assert p4.irr([1, 2, 3]) is None


def test_financing_identity():
    r = p4.financing([-100, 50, 80], equity=20, rate=0.1)
    # 80 차입 → 이자 8 → 잔액 38 → 이자 3.8 → 상환 후 현금 38.2
    assert r["interest"] == pytest.approx(11.8) and r["end_debt"] == 0 and r["profit_after"] == pytest.approx(30 - 11.8)


@pytest.mark.parametrize("patch,msg", [
    ({"costs": [{"name": "a", "amount": 1, "schedule": {2027: .5}}]}, "100%"),
    ({"costs": [{"name": "a", "amount": 1, "schedule": {2040: 1}}]}, "밖의 연도"),
    ({"costs": [{"name": "a", "pct": .1, "of": ["조성비"], "schedule": {2027: 1}}]}, "먼저 입력"),
    ({"discount_rate": 4.5}, "할인율"),
    ({"revenues": [{"name": "a", "landuse": "없는용지", "unit_price": 1, "schedule": {2029: 1}}]}, "면적이 없습니다")])
def test_feasibility_input_errors(patch, msg):
    with pytest.raises(InputError, match=msg):
        p4.calculate(fs(**patch))


def test_delay_matches_direct_calculation():
    r = p4.calculate(fs())
    assert p4.delay(r)[1]["npv"] == pytest.approx(p4.npv(.1, [-100, 0, 0, 242]))


# ── 문안 수치 검증 ──
M = [{"label": "NPV", "value": 46617.99, "unit": "백만원", "source": "x"}, {"label": "면적", "value": 320000.0, "unit": "㎡", "source": "x"},
     {"label": "IRR", "value": 8.909, "unit": "%", "source": "x"}]


def test_check_numbers_units_rounding_and_fabrication():
    ok = "1. 면적 32만㎡, NPV 466억원(46,618백만원), IRR 8.9%로 「도시개발법」 제3조 및 별표 2 검토"
    assert llm.check_numbers(ok, M) == []
    assert [b["수치"] for b in llm.check_numbers("NPV 467억원, IRR 9.8%, 320,000세대", M)] == ["467억원", "9.8%", "320,000세대"]


def test_openai_request_shape(settings):
    openai = pytest.importorskip("openai")
    try:                                    # openai 판에 따라 의존하는 HTTP 라이브러리가 다르다
        import httpx2 as httpx
    except ImportError:
        httpx = pytest.importorskip("httpx")
    seen = {}

    def handler(req):
        seen.update(url=str(req.url), body=json.loads(req.content))
        return httpx.Response(200, json={"id": "r", "object": "response", "created_at": 0, "model": "m", "status": "completed",
            "parallel_tool_calls": True, "tool_choice": "auto", "tools": [], "output": [{"type": "message", "id": "m", "role": "assistant",
            "status": "completed", "content": [{"type": "output_text", "text": "NPV 999억원", "annotations": []}]}]})
    client = openai.OpenAI(api_key="k", http_client=httpx.Client(transport=httpx.MockTransport(handler)))
    r = llm.generate(Settings(home=settings.home, llm_model="m"), M, "요약", client)
    assert seen["url"].endswith("/v1/responses") and seen["body"]["model"] == "m"
    assert r["unverified"][0]["수치"] == "999억원"
    with pytest.raises(ConfigError):
        llm.generate(settings, M, "요약", client)


# ── 외부 API ──
def test_retry_then_success_and_key_redaction():
    import requests
    s = Session(Res("", 503), requests.ConnectionError("boom key=SECRETKEY&x"), Res("ok"))
    assert http_get("u", {}, s, sleep=lambda _: None).status_code == 200
    with pytest.raises(ProviderError) as e:
        http_get("u", {}, Session(requests.ConnectionError("url?key=SECRETKEY&x")), retries=1)
    assert "SECRETKEY" not in str(e.value)
    s = Session(Res("", 403), Res("ok"))
    with pytest.raises(ProviderError):
        http_get("u", {}, s, sleep=lambda _: None)
    assert len(s.calls) == 1                       # 권한 오류는 재시도하지 않는다


def test_vworld_paging_and_errors(settings):
    page = lambda n, tot: Res({"response": {"status": "OK", "page": {"total": str(tot), "current": str(n)},
                                            "result": {"featureCollection": {"features": [{"n": n}]}}}})
    s = Session(page(1, 2), page(2, 2))
    assert len(VWorldClient(settings, s).features("L", (0, 0, 1, 1))["features"]) == 2
    assert s.calls[1][1]["page"] == 2 and s.calls[0][1]["geomFilter"].startswith("BOX(")
    assert VWorldClient(settings, Session(Res({"response": {"status": "NOT_FOUND"}}))).features("L", (0, 0, 1, 1))["features"] == []
    with pytest.raises(ProviderError):
        VWorldClient(settings, Session(page(1, 9))).features("L", (0, 0, 1, 1), max_pages=1)


def test_molit_land_trades_and_building_codes(settings):
    xml = ("<response><header><resultCode>000</resultCode></header><body><items>"
           "<item><dealAmount>12,000</dealAmount><dealArea>100</dealArea><cdealType></cdealType></item>"
           "<item><dealAmount>1</dealAmount><dealArea>1</dealArea><cdealType>O</cdealType></item></items><totalCount>2</totalCount></body></response>")
    r = MolitClient(settings, Session(Res(xml))).land_trades("41131", "202506")
    assert len(r) == 1 and r[0]["won_per_m2"] == 1_200_000
    s = Session(Res("<response><header><resultCode>00</resultCode></header><body><totalCount>0</totalCount></body></response>"))
    MolitClient(settings, s).building_titles("4113110100200120034")
    p = s.calls[0][1]
    assert (p["sigunguCd"], p["bjdongCd"], p["platGbCd"], p["bun"], p["ji"]) == ("41131", "10100", "1", "0012", "0034")
    with pytest.raises(ProviderError, match="30"):
        MolitClient(settings, Session(Res("<r><cmmMsgHeader><returnReasonCode>30</returnReasonCode><returnAuthMsg>NOT REGISTERED</returnAuthMsg></cmmMsgHeader></r>"))).land_trades("41131", "202506")


# ── 저장소와 전체 흐름 ──
def test_failed_save_leaves_nothing(db):
    pid = db.ensure_project("p")
    m = {"key": "a", "label": "a", "value": 1}
    with pytest.raises(Exception):
        db.save_run(pid, "x", {}, metrics=[m, m])      # 키 중복
    assert db.runs(pid) == []


def test_formula_injection_is_text(tmp_path):
    from urbanauto import xl
    wb = openpyxl.Workbook()
    xl.put(wb.active, 1, 1, '=HYPERLINK("http://x")')
    wb.save(tmp_path / "a.xlsx")
    assert openpyxl.load_workbook(tmp_path / "a.xlsx").active["A1"].data_type == "s"


def test_end_to_end(tmp_path):
    s = Settings(home=tmp_path)
    cfg = project.load(demo.create(tmp_path / "demo"))
    res = project.execute(cfg, s, log=lambda _: None)
    assert {p.name for p in res["out"].iterdir()} == {"1_법령검토서.xlsx", "2_토지조서.xlsx", "2_편입필지.gpkg", "2_편입필지.dxf",
                                                      "3_토지이용계획.xlsx", "4_사업타당성.xlsx", "5_검토보고서.pptx"}
    db = Database(s.db_path)
    pc = db.latest(res["project_id"], "parcel")["metrics"]
    assert pc["parcel.area"]["value"] == pytest.approx(320000) and pc["parcel.checks"]["value"] == 1
    # 채택 대안(대안1)의 세대수가 법령·보고서까지 같은 값으로 이어지는지
    units = db.latest(res["project_id"], "landuse", "대안1")["metrics"]["landuse.units"]["value"]
    sc = db.latest(res["project_id"], "law")["tables"]["screening"]
    assert f"{units:,.0f}세대" in [r["계획"] for r in sc]
    text = "\n".join(sh.text_frame.text for sl in Presentation(res["out"] / "5_검토보고서.pptx").slides for sh in sl.shapes if sh.has_text_frame)
    assert f"{units:,.0f}세대" in text and "이(가)" not in text
    layers, issues = cad.read_polygons(res["out"] / "2_편입필지.dxf")       # 산출 DXF를 다시 읽어 면적 보존 확인
    assert sum(p.area for k in ("UA_FULL", "UA_PARTIAL") for p in layers[k]) == pytest.approx(320000, abs=1) and not issues


def test_adopted_scenario_is_used_everywhere_and_removed_ones_vanish(tmp_path, monkeypatch, capsys):
    from urbanauto import cli
    monkeypatch.setenv("URBANAUTO_HOME", str(tmp_path))
    s = Settings(home=tmp_path)
    cfg = project.load(demo.create(tmp_path / "demo"))
    cfg["scenario"] = "대안2"
    res = project.execute(cfg, s, log=lambda _: None)
    db = Database(s.db_path)
    units = db.latest(res["project_id"], "landuse", "대안2")["metrics"]["landuse.units"]["value"]
    assert cli.main(["prompt", cfg["name"]]) == 0
    out = capsys.readouterr().out
    assert f"세대수: {units:,.0f}세대" in out and "토지이용계획 대안1" not in out
    cfg["scenario"], cfg["landuse"]["scenarios"] = "대안1", {"대안1": cfg["landuse"]["scenarios"]["대안1"]}
    project.execute(cfg, s, log=lambda _: None)
    assert db.scenarios(res["project_id"]) == ["대안1"]


def test_failed_step_stops_and_is_recorded(tmp_path):
    s = Settings(home=tmp_path)
    cfg = project.load(demo.create(tmp_path / "demo"))
    cfg["parcel"]["boundary_layer"] = "없는레이어"
    with pytest.raises(InputError, match="있는 레이어: 구역계"):
        project.execute(cfg, s, log=lambda _: None)
    runs = Database(s.db_path).runs(1)
    assert [(r["program"], r["status"]) for r in runs] == [("parcel", "error")]


def test_narrative_does_not_hide_warnings(tmp_path):
    s = Settings(home=tmp_path)
    cfg = project.load(demo.create(tmp_path / "demo"))
    res = project.execute(cfg, s, log=lambda _: None)
    p5_report.build(Database(s.db_path), res["project_id"], "x", tmp_path / "n.pptx", "대안2", None, "직접 쓴 문안")
    text = "\n".join(sh.text_frame.text for sh in Presentation(tmp_path / "n.pptx").slides[0].shapes if sh.has_text_frame)
    assert "직접 쓴 문안" in text and "용적률(공동주택1)" in text


def test_josa():
    assert [p5_report._josa(w) for w in ("답", "대", "대안1", "대안2")] == ["답이", "대가", "대안1이", "대안2가"]
