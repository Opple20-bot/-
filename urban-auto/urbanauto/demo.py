"""시연용 가상 자료 생성. 실제 위치·필지·단가가 아니다."""
from __future__ import annotations

import csv
import json
from pathlib import Path

import ezdxf
import geopandas as gpd
import yaml
from shapely.geometry import Polygon, box

X0, Y0, EPSG = 200000.0, 550000.0, 5186
W, H = 640.0, 500.0
B = lambda a, b, c, d: box(X0 + a, Y0 + b, X0 + c, Y0 + d)

LANDUSE = {      # 구역(640×500m)을 빈틈없이 나눈 가상 배치
    "공동주택1": [B(0, 15, 200, 240)], "공동주택2": [B(325, 15, 525, 240)], "공동주택3": [B(0, 260, 180, 500)],
    "단독주택": [B(200, 15, 300, 240)], "상업": [B(325, 260, 430, 500)], "준주거": [B(430, 260, 540, 500)],
    "학교": [B(525, 15, 640, 130)], "근린공원": [B(180, 260, 300, 500)], "어린이공원": [B(525, 130, 640, 240)],
    "완충녹지": [B(540, 260, 640, 500)],
    "도로": [B(300, 0, 325, 500), B(0, 240, 300, 260), B(325, 240, 640, 260), B(0, 0, 300, 15), B(325, 0, 640, 15)],
}


def _dxf(path: Path, layers: dict[str, list]) -> None:
    doc = ezdxf.new("R2010")
    doc.header["$INSUNITS"] = 6
    for name, polys in layers.items():
        doc.layers.add(name)
        for p in polys:
            doc.modelspace().add_lwpolyline(list(p.exterior.coords)[:-1], close=True, dxfattribs={"layer": name})
    doc.saveas(path)


def _law(version: str, far: int, extra: bool) -> dict:
    arts = [{"조문번호": "1", "조문여부": "전문", "조문내용": "제1장 총칙"},
            {"조문번호": "1", "조문여부": "조문", "조문제목": "목적", "조문내용": "제1조(목적) 이 조례는 시연을 위하여 만든 가상의 조례이다."},
            {"조문번호": "20", "조문여부": "조문", "조문제목": "용적률", "조문내용": "제20조(용적률)", "항": {
                "항내용": "① 용도지역별 용적률은 다음 각 호와 같다.",
                "호": [{"호내용": f"1. 제2종일반주거지역: {far}퍼센트 이하"}, {"호내용": "2. 준주거지역: 400퍼센트 이하"}]}}]
    if extra:
        arts.append({"조문번호": "20", "조문가지번호": "2", "조문여부": "조문", "조문제목": "용적률의 완화",
                     "조문내용": "제20조의2(용적률의 완화) 공공시설을 제공하는 경우 위원회 심의를 거쳐 완화할 수 있다."})
    return {"meta": {"name": "가상시 도시계획 조례(시연용)", "law_id": "DEMO", "mst": f"DEMO-{version}",
                     "promulgated": version, "effective": version}, "법령": {"조문": {"조문단위": arts}}}


def create(folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    _dxf(folder / "구역계.dxf", {"구역계": [B(0, 0, W, H)]})
    _dxf(folder / "토지이용계획.dxf", {"구역계": [B(0, 0, W, H)], **LANDUSE})

    # 지적: 80×62.5m 격자를 비틀어 구역 밖까지 배치 → 전부·일부 편입이 함께 나온다
    jimok = ["답", "전", "임", "답", "대", "전", "도", "답", "구", "임", "잡"]
    recs, rows, n = [], [], 0
    pt = lambda i, j: (X0 - 40 + i * 80 + j * 4, Y0 - 30 + j * 62.5 + i * 3)
    for j in range(9):
        for i in range(9):
            n += 1
            poly = Polygon([pt(i, j), pt(i + 1, j), pt(i + 1, j + 1), pt(i, j + 1)])
            jm = jimok[(i * 3 + j * 5) % len(jimok)]
            pnu = f"99999101001{n:04d}0000"
            recs.append({"PNU": pnu, "JIBUN": f"{n}{jm}", "geometry": poly})
            owner = "국유지" if jm in "도구" else "법인" if n % 7 == 0 else "개인"
            off = poly.area * (1.09 if n == 33 else 1 + ((n % 5) - 2) / 1000)      # 33번: 면적 불일치 시연
            rows.append([pnu, f"{off:.1f}", owner, 90000 + (n % 6) * 15000])
    gpd.GeoDataFrame(recs, crs=EPSG).to_file(folder / "지적도.shp", encoding="cp949")
    with open(folder / "토지대장.csv", "w", newline="", encoding="utf-8-sig") as f:
        csv.writer(f).writerows([["PNU", "공부면적", "소유구분", "개별공시지가"], *rows])
    gpd.GeoDataFrame({"용도지역": ["자연녹지지역", "생산녹지지역"]}, geometry=[B(-100, -100, 470, 700), B(470, -100, 900, 700)],
                     crs=EPSG).to_file(folder / "용도지역.gpkg", driver="GPKG")
    for v, far, extra in (("20250101", 230, False), ("20260701", 220, True)):
        (folder / f"조례_{v}.json").write_text(json.dumps(_law(v, far, extra), ensure_ascii=False, indent=1), encoding="utf-8")

    def items(far):
        z2 = "제2종일반주거지역"
        apt = [{"name": f"공동주택{k}", "group": "주택", "zone": z2, "far": far, "gfa_per_unit": 110, "hh_size": 2.3} for k in (1, 2, 3)]
        return apt + [
            {"name": "단독주택", "group": "주택", "zone": "제1종일반주거지역", "far": 150, "units": 75, "hh_size": 2.3},
            {"name": "준주거", "group": "상업·업무", "zone": "준주거지역", "far": 350},
            {"name": "상업", "group": "상업·업무", "zone": "일반상업지역", "far": 600},
            {"name": "학교", "group": "기반시설"}, {"name": "근린공원", "group": "기반시설", "park": True},
            {"name": "어린이공원", "group": "기반시설", "park": True}, {"name": "완충녹지", "group": "기반시설", "park": True},
            {"name": "도로", "group": "기반시설"}]
    cfg = {
        "name": "가상지구 도시개발(시연용)", "kind": "도시개발", "scenario": "대안1",
        "parcel": {"boundary": "구역계.dxf", "boundary_layer": "구역계", "parcels": "지적도.shp", "attributes": "토지대장.csv",
                   "zoning": "용도지역.gpkg", "epsg": EPSG, "sliver": 1.0},
        "landuse": {"dxf": {"path": "토지이용계획.dxf", "boundary_layer": "구역계", "layers": {k: k for k in LANDUSE}},
                    "scenarios": {"대안1": items(200), "대안2": items(260)}},
        "law": {"import": ["조례_20250101.json", "조례_20260701.json"],
                "articles": [["가상시 도시계획 조례(시연용)", "제20조"], ["가상시 도시계획 조례(시연용)", "제20조의2"]]},
        "feasibility": {
            "base_year": 2027, "end_year": 2033, "discount_rate": 0.045,
            "revenues": [
                *[{"name": f"공동주택용지{k} 매각", "landuse": f"공동주택{k}", "unit_price": 2200000,
                   "schedule": {2029 + k - 1: 0.4, 2030 + k - 1: 0.6}} for k in (1, 2, 3)],
                {"name": "단독주택용지 매각", "landuse": "단독주택", "unit_price": 1500000, "schedule": {2030: 0.3, 2031: 0.4, 2032: 0.3}},
                {"name": "준주거용지 매각", "landuse": "준주거", "unit_price": 2600000, "schedule": {2031: 0.5, 2032: 0.5}},
                {"name": "상업용지 매각", "landuse": "상업", "unit_price": 3500000, "schedule": {2031: 0.3, 2032: 0.4, 2033: 0.3}},
                {"name": "학교용지 매각", "landuse": "학교", "unit_price": 700000, "schedule": {2030: 1.0}}],
            "costs": [
                {"name": "용지비", "area": 320000, "unit_price": 780000, "schedule": {2027: 0.5, 2028: 0.5}},
                {"name": "조성비", "area": 320000, "unit_price": 290000, "schedule": {2028: 0.2, 2029: 0.4, 2030: 0.3, 2031: 0.1}},
                {"name": "설계·감리비", "pct": 0.07, "of": ["조성비"], "schedule": {2027: 0.4, 2028: 0.3, 2029: 0.2, 2030: 0.1}},
                {"name": "부담금", "amount": 14000, "schedule": {2028: 0.5, 2029: 0.5}},
                {"name": "판매비", "pct": 0.015, "of": "매출", "schedule": {2029: 0.2, 2030: 0.3, 2031: 0.3, 2032: 0.2}},
                {"name": "일반관리비", "pct": 0.03, "of": ["용지비", "조성비"], "schedule": {y: 0.2 for y in range(2027, 2032)}},
                {"name": "예비비", "pct": 0.05, "of": ["조성비"], "schedule": {2029: 0.5, 2030: 0.5}}],
            "loan": {"equity": 50000, "rate": 0.055}},
        "report": {}}
    path = folder / "project.yaml"
    path.write_text("# 시연용 가상 자료. 단가·할인율·금리는 모두 설명을 위한 가정값이다.\n"
                    + yaml.safe_dump(cfg, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return path
