"""P2 토지조서: 구역계와 지적도를 중첩해 편입 필지·면적·지목·소유·용도지역을 집계한다."""
from __future__ import annotations

import re
from pathlib import Path

import geopandas as gpd
import pandas as pd
from openpyxl import Workbook
from pyproj import CRS
from shapely import make_valid
from shapely.ops import unary_union

from . import cad, xl
from .db import Database, file_hash
from .errors import InputError

# 지적도 지번 끝에 붙는 부호 → 지목 (공간정보관리법상 28개 지목)
JIMOK = {"전": "전", "답": "답", "과": "과수원", "목": "목장용지", "임": "임야", "광": "광천지", "염": "염전", "대": "대",
         "장": "공장용지", "학": "학교용지", "차": "주차장", "주": "주유소용지", "창": "창고용지", "도": "도로",
         "철": "철도용지", "제": "제방", "천": "하천", "구": "구거", "유": "유지", "양": "양어장", "수": "수도용지",
         "공": "공원", "체": "체육용지", "원": "유원지", "종": "종교용지", "사": "사적지", "묘": "묘지", "잡": "잡종지"}
COLUMNS = {      # 자주 쓰이는 필드명. 다르면 columns 인자로 지정한다.
    "pnu": ["PNU", "고유번호", "필지고유번호", "A1"],
    "jibun": ["JIBUN", "지번"],
    "jimok": ["지목", "지목명", "JIMOK", "lndcgrCodeNm"],
    "official_area": ["공부면적", "토지면적", "면적", "lndpclAr"],
    "owner_type": ["소유구분", "소유구분명", "posesnSeCodeNm"],
    "price": ["개별공시지가", "공시지가", "JIGA", "pblntfPclnd"],
}
AREA_DIFF = 0.05      # 공부면적과 구적면적 차이가 5%를 넘으면 확인 목록에 올린다


def read_vector(path: str | Path, epsg: int | None = None, layer: str | None = None, scale: float = 1.0):
    """SHP/GPKG/GeoJSON/DXF → GeoDataFrame(좌표계 확정). 반환: (gdf, 도면 오류)"""
    path = Path(path)
    if not path.is_file():
        raise InputError(f"파일이 없습니다: {path}")
    if path.suffix.lower() in (".dxf", ".dwg"):
        if epsg is None:
            raise InputError("DXF에는 좌표계 정보가 없습니다. EPSG 코드를 지정하세요(중부원점 5186, 동부원점 5187 등).")
        layers, issues = cad.read_polygons(path, scale)
        names = [layer] if layer else list(layers)
        if layer and layer not in layers:
            raise InputError(f"레이어 '{layer}'에 닫힌 폴리라인이 없습니다. 있는 레이어: {', '.join(layers) or '없음'}")
        rows = [{"layer": n, "geometry": cad.layer_region(layers[n], n, issues)} for n in names]
        if not rows:
            raise InputError("DXF에 닫힌 폴리라인이 없습니다.")
        return gpd.GeoDataFrame(rows, crs=epsg), issues
    kwargs = {}
    if path.suffix.lower() == ".shp" and not path.with_suffix(".cpg").exists():
        kwargs["encoding"] = "cp949"      # 국내 배포 SHP의 통상 인코딩
    if layer:
        kwargs["layer"] = layer
    try:
        gdf = gpd.read_file(path, **kwargs)
    except Exception as e:
        raise InputError(f"공간자료를 읽을 수 없습니다: {path.name} ({e})")
    if gdf.crs is None:
        if epsg is None:
            raise InputError(f"{path.name}에 좌표계(.prj)가 없습니다. EPSG 코드를 지정하세요.")
        gdf = gdf.set_crs(epsg)
    return gdf, []


def _column(gdf, key: str, columns: dict | None):
    if columns and columns.get(key):
        if columns[key] not in gdf.columns:
            raise InputError(f"지정한 필드 '{columns[key]}'가 없습니다. 있는 필드: {', '.join(map(str, gdf.columns))}")
        return columns[key]
    lower = {str(c).lower(): c for c in gdf.columns}
    return next((lower[c.lower()] for c in COLUMNS[key] if c.lower() in lower), None)


def _num(s):
    return pd.to_numeric(s.astype(str).str.replace(",", ""), errors="coerce")


def _polygons_only(geom):
    if geom.geom_type in ("Polygon", "MultiPolygon"):
        return geom
    parts = [g for g in getattr(geom, "geoms", []) if g.geom_type in ("Polygon", "MultiPolygon")]
    return unary_union(parts)


def analyze(boundary: gpd.GeoDataFrame, parcels: gpd.GeoDataFrame, epsg: int = 5186, sliver: float = 1.0,
            columns: dict | None = None, attrs: pd.DataFrame | None = None,
            zoning: gpd.GeoDataFrame | None = None, zone_column: str | None = None) -> dict:
    crs = CRS.from_epsg(epsg)
    if not crs.is_projected or crs.axis_info[0].unit_name != "metre":
        raise InputError(f"EPSG:{epsg}은 m 단위 투영좌표계가 아니어서 면적을 계산할 수 없습니다.")
    checks: list[dict] = []
    area = _polygons_only(make_valid(unary_union(boundary.to_crs(epsg).geometry.values)))
    if area.is_empty or area.area <= 0:
        raise InputError("구역계 면적이 0입니다.")

    p = parcels.to_crs(epsg).reset_index(drop=True)
    col = {k: _column(p, k, columns) for k in COLUMNS}
    if not col["pnu"]:
        raise InputError(f"PNU 필드를 찾지 못했습니다. 있는 필드: {', '.join(map(str, p.columns))}")
    df = gpd.GeoDataFrame({"pnu": p[col["pnu"]].astype(str).str.strip()}, geometry=p.geometry, crs=p.crs)
    for k in ("jibun", "jimok", "owner_type"):
        df[k] = p[col[k]].astype(str).str.strip() if col[k] else None
    for k in ("official_area", "price"):
        df[k] = _num(p[col[k]]) if col[k] else None

    empty = df.geometry.isna() | df.geometry.is_empty
    for pnu in df.loc[empty, "pnu"]:
        checks.append({"구분": "도형 없음", "PNU": pnu, "내용": "지적도에 도형이 없어 제외"})
    df = df[~empty]
    df = df[df.intersects(area)].copy()
    if df.empty:
        raise InputError("구역계와 겹치는 필지가 없습니다. 두 자료의 좌표계(EPSG)와 도면 단위를 확인하세요.")
    for pnu in df.loc[~df.geometry.is_valid, "pnu"]:
        checks.append({"구분": "도형 보정", "PNU": pnu, "내용": "꼬인 도형을 자동 보정 — 경계 확인"})
    df["geometry"] = df.geometry.map(lambda g: _polygons_only(make_valid(g)))

    dup = df["pnu"].duplicated(keep=False)
    if dup.any():
        for pnu, g in df[dup].groupby("pnu"):
            checks.append({"구분": "PNU 중복", "PNU": pnu, "내용": f"도형 {len(g)}개를 한 필지로 합산"})
        df = df.dissolve("pnu", aggfunc="first").reset_index()
    for pnu in df.loc[~df["pnu"].str.fullmatch(r"\d{10}[12]\d{8}"), "pnu"]:
        checks.append({"구분": "PNU 형식", "PNU": pnu, "내용": "19자리 PNU 형식이 아님"})

    if attrs is not None:      # 토지대장·토지특성 자료를 PNU로 결합
        a = attrs.copy()
        acol = {k: _column(a, k, None) for k in COLUMNS}
        if not acol["pnu"]:
            raise InputError("속성 파일에 PNU 필드가 없습니다.")
        a["_pnu"] = a[acol["pnu"]].astype(str).str.strip()
        a = a.drop_duplicates("_pnu").set_index("_pnu")
        for k in ("jimok", "owner_type", "official_area", "price"):
            if acol[k]:
                v = df["pnu"].map(a[acol[k]])
                v = _num(v) if k in ("official_area", "price") else v
                df[k] = v.where(v.notna(), df[k])
        for pnu in df.loc[~df["pnu"].isin(a.index), "pnu"]:
            checks.append({"구분": "대장 미결합", "PNU": pnu, "내용": "속성 파일에 없는 필지"})

    # 지목 필드가 없으면 지번 끝 부호에서 읽는다('123-4대')
    def jimok(row):
        v = row["jimok"]
        if isinstance(v, str) and v and v.lower() not in ("nan", "none"):
            return JIMOK.get(v, v)
        m = re.search(r"\d\s*([가-힣])$", str(row["jibun"] or ""))
        return JIMOK.get(m[1], "미상") if m else "미상"
    df["jimok"] = df.apply(jimok, axis=1)
    df["owner_type"] = df["owner_type"].map(lambda v: v if isinstance(v, str) and v not in ("", "nan", "None") else "미상")

    inter = df.geometry.intersection(area).map(_polygons_only)
    df["gis_area"], df["in_area"] = df.geometry.area, inter.area
    small = df["in_area"] < sliver
    for r in df[small & (df["in_area"] > 0.005)].itertuples():
        checks.append({"구분": "경계 접촉", "PNU": r.pnu, "내용": f"편입 {r.in_area:.2f}㎡ — 도면 오차로 보고 제외, 확인 필요"})
    dropped = float(df.loc[small, "in_area"].sum())
    df, inter = df[~small].copy(), inter[~small]
    if df.empty:
        raise InputError("기준 면적 이상 편입되는 필지가 없습니다.")
    df["status"] = ["전부" if g - i < sliver else "일부" for g, i in zip(df["gis_area"], df["in_area"])]
    df["ratio"] = (df["in_area"] / df["gis_area"]).clip(upper=1)
    # 전부 편입 필지는 공부면적, 일부 편입 필지는 구적면적을 적용(분할측량 전 잠정값)
    full = (df["status"] == "전부") & df["official_area"].notna()
    df["applied"] = df["official_area"].where(full, df["in_area"]).astype(float)
    for r in df[df["official_area"].notna()].itertuples():
        if r.official_area <= 0 or abs(r.gis_area - r.official_area) / r.official_area > AREA_DIFF:
            checks.append({"구분": "면적 불일치", "PNU": r.pnu,
                           "내용": f"공부 {r.official_area:,.1f}㎡ / 구적 {r.gis_area:,.1f}㎡"})

    covered = unary_union(inter.values).area
    overlap = float(df["in_area"].sum()) - covered
    gap = area.area - covered
    if gap > max(sliver, area.area * 0.0005):
        checks.append({"구분": "지적 공백", "PNU": "-", "내용": f"구역 안에 필지가 없는 면적 {gap:,.1f}㎡"})
    if overlap > sliver:
        checks.append({"구분": "필지 중첩", "PNU": "-", "내용": f"필지끼리 겹치는 면적 {overlap:,.1f}㎡"})

    zones: list[dict] = []
    if zoning is not None:
        z = zoning.to_crs(epsg)
        zc = zone_column or next((c for c in ("용도지역", "uname", "UNAME", "ZONE_NM") if c in z.columns), None)
        if not zc or zc not in z.columns:
            raise InputError(f"용도지역 이름 필드를 지정하세요. 있는 필드: {', '.join(map(str, z.columns))}")
        for name, g in z.groupby(zc):
            a = _polygons_only(make_valid(unary_union(g.geometry.values))).intersection(area).area
            if a >= sliver:
                zones.append({"용도지역": name, "면적": a, "비율": a / area.area})
        total = sum(x["면적"] for x in zones)
        if abs(total - area.area) > max(sliver, area.area * 0.001):
            checks.append({"구분": "용도지역 합계", "PNU": "-", "내용": f"용도지역 합계와 구역면적 차이 {total - area.area:+,.1f}㎡"})
        zones.sort(key=lambda x: -x["면적"])

    df["in_geometry"] = inter
    df = df.sort_values("pnu").reset_index(drop=True)
    return {"parcels": df, "zones": zones, "checks": checks, "boundary": area,
            "summary": {"boundary_area": area.area, "in_area": float(df["in_area"].sum()),
                        "applied_area": float(df["applied"].sum()), "count": len(df),
                        "partial": int((df["status"] == "일부").sum()), "gap": gap, "overlap": overlap,
                        "dropped": dropped}}


def group(df: pd.DataFrame, key: str) -> list[dict]:
    g = df.groupby(key)["applied"].agg(["count", "sum"]).sort_values("sum", ascending=False)
    total = df["applied"].sum()
    return [{key: k, "필지수": int(r["count"]), "면적": float(r["sum"]), "비율": float(r["sum"] / total)}
            for k, r in g.iterrows()]


def export(res: dict, path: Path, meta: str) -> None:
    df, s = res["parcels"], res["summary"]
    wb = Workbook()
    ws0, ws = wb.active, wb.create_sheet("토지조서")
    ws0.title = "총괄"

    r0 = xl.title(ws, "토지조서", meta + " · 적용면적: 전부 편입=공부면적, 일부 편입=구적면적(분할측량 전 잠정)")
    cols = ["연번", "PNU", "지번", "지목", "소유구분", "공부면적(㎡)", "구적면적(㎡)", "편입 구적(㎡)", "편입률", "편입구분",
            "적용면적(㎡)", "개별공시지가(원/㎡)"]
    xl.header(ws, r0, cols)
    first, last = r0 + 1, r0 + len(df)
    for i, p in enumerate(df.itertuples(), first):
        num = lambda v: None if pd.isna(v) else round(float(v), 2)
        for j, v in enumerate([i - r0, p.pnu, p.jibun, p.jimok, p.owner_type], 1):
            xl.put(ws, i, j, v)
        xl.put(ws, i, 6, num(p.official_area), "#,##0.0", "input")
        xl.put(ws, i, 7, num(p.gis_area), "#,##0.0")
        xl.put(ws, i, 8, num(p.in_area), "#,##0.0")
        xl.put(ws, i, 9, f"=H{i}/G{i}", "0.0%", "formula")
        xl.put(ws, i, 10, p.status)
        xl.put(ws, i, 11, f'=IF(AND(J{i}="전부",F{i}<>""),F{i},H{i})', "#,##0.0", "formula")
        xl.put(ws, i, 12, num(p.price), "#,##0", "input")
    t = last + 1
    for j in range(1, 13):
        xl.put(ws, t, j, "합계" if j == 1 else None, kind="total")
    for c in "GHK":
        cell = ws[f"{c}{t}"]
        cell.value, cell.number_format = f"=SUM({c}{first}:{c}{last})", "#,##0.0"
    xl.widths(ws, [6, 22, 14, 11, 12, 13, 13, 13, 9, 9, 14, 17])
    xl.page(ws, repeat_row=r0)
    ws.auto_filter.ref = f"A{r0}:L{last}"

    r = xl.title(ws0, "편입토지 총괄표", meta)
    for label, value in [("구역면적(구적)", s["boundary_area"]), ("필지 편입 합계(구적)", s["in_area"]),
                         ("지적 공백", s["gap"]), ("필지 중첩", s["overlap"])]:
        xl.put(ws0, r, 1, label)
        xl.put(ws0, r, 2, round(value, 1), "#,##0.0")
        r += 1
    for heading, key, col in (("지목별", "jimok", "D"), ("소유구분별", "owner_type", "E"), ("편입구분별", "status", "J")):
        r += 1
        xl.header(ws0, r, [heading, "필지수", "면적(㎡)", "구성비"])
        items = group(df, key)
        a, b = r + 1, r + len(items)
        for i, it in enumerate(items, a):
            rng = lambda c: f"토지조서!${c}${first}:${c}${last}"
            xl.put(ws0, i, 1, it[key])
            xl.put(ws0, i, 2, f"=COUNTIF({rng(col)},A{i})", "#,##0", "formula")
            xl.put(ws0, i, 3, f"=SUMIF({rng(col)},A{i},{rng('K')})", "#,##0.0", "formula")
            xl.put(ws0, i, 4, f"=C{i}/C{b + 1}", "0.0%", "formula")
        r = b + 1
        xl.put(ws0, r, 1, "합계", kind="total")
        for c, fmt in ((2, "#,##0"), (3, "#,##0.0"), (4, "0.0%")):
            letter = "ABCD"[c - 1]
            cell = xl.put(ws0, r, c, None, fmt, "total")
            cell.value = f"=SUM({letter}{a}:{letter}{b})"
        r += 1
    if res["zones"]:
        r += 1
        xl.header(ws0, r, ["용도지역", "", "면적(㎡)", "구성비"])
        for z in res["zones"]:
            r += 1
            xl.put(ws0, r, 1, z["용도지역"])
            xl.put(ws0, r, 2, None)
            xl.put(ws0, r, 3, round(z["면적"], 1), "#,##0.0")
            xl.put(ws0, r, 4, z["비율"], "0.0%")
    xl.widths(ws0, [26, 13, 16, 11])
    xl.page(ws0, landscape=False)

    ws2 = wb.create_sheet("확인필요")
    r = xl.title(ws2, "확인이 필요한 항목", "자동으로 고치지 않고 담당자 판단을 기다리는 항목이다.")
    xl.header(ws2, r, ["구분", "PNU", "내용", "조치 결과"])
    for c in res["checks"]:
        r += 1
        for j, k in enumerate(("구분", "PNU", "내용"), 1):
            xl.put(ws2, r, j, c.get(k, "-"))
        xl.put(ws2, r, 4, None, kind="input")
    xl.widths(ws2, [15, 24, 70, 30])
    xl.page(ws2, repeat_row=4)
    wb.save(path)


def run(db: Database, project_id: int, out: Path, boundary_path, parcel_path, epsg: int = 5186,
        boundary_layer: str | None = None, scale: float = 1.0, sliver: float = 1.0, columns: dict | None = None,
        attrs_path=None, zoning_path=None, zone_column: str | None = None, vworld=None) -> dict:
    b, issues = read_vector(boundary_path, epsg, boundary_layer, scale)
    if vworld is not None:      # 파일 대신 브이월드 연속지적도 사용
        fc = vworld.features(vworld.CADASTRE, tuple(b.to_crs(epsg).total_bounds), f"EPSG:{epsg}")
        if not fc["features"]:
            raise InputError("브이월드에서 필지를 찾지 못했습니다. 구역계 좌표계를 확인하세요.")
        parcels, src = gpd.GeoDataFrame.from_features(fc, crs=epsg), "브이월드 연속지적도"
    else:
        parcels, _ = read_vector(parcel_path, epsg)
        src = Path(parcel_path).name
    attrs = None
    if attrs_path:
        try:
            attrs = pd.read_csv(attrs_path, dtype=str, encoding="utf-8-sig")
        except UnicodeDecodeError:
            attrs = pd.read_csv(attrs_path, dtype=str, encoding="cp949")
    zoning = read_vector(zoning_path, epsg)[0] if zoning_path else None
    res = analyze(b, parcels, epsg, sliver, columns, attrs, zoning, zone_column)
    res["checks"] = [{"구분": "도면: " + i["구분"], "PNU": "-", "내용": f"[{i['레이어']}] {i['내용']}"} for i in issues] + res["checks"]
    df, s = res["parcels"], res["summary"]

    export(res, out / "2_토지조서.xlsx", f"지적 자료: {src} · EPSG:{epsg}")
    gis = gpd.GeoDataFrame(df.drop(columns=["geometry", "in_geometry"]), geometry=list(df["in_geometry"]), crs=epsg)
    gpkg = out / "2_편입필지.gpkg"
    gpkg.unlink(missing_ok=True)
    gis.to_file(gpkg, layer="편입필지", driver="GPKG")
    gpd.GeoDataFrame({"이름": ["구역계"]}, geometry=[res["boundary"]], crs=epsg).to_file(gpkg, layer="구역계", driver="GPKG")
    groups = {"UA_BOUNDARY": [(res["boundary"], "")]}
    for r in df.itertuples():
        groups.setdefault("UA_FULL" if r.status == "전부" else "UA_PARTIAL", []).append((r.in_geometry, r.jibun or r.pnu))
    cad.write_polygons(out / "2_편입필지.dxf", groups, {"UA_BOUNDARY": 1, "UA_FULL": 3, "UA_PARTIAL": 30})

    metrics = [
        {"key": "parcel.area", "label": "구역면적", "value": s["boundary_area"], "unit": "㎡", "source": "구역계 구적"},
        {"key": "parcel.count", "label": "편입 필지수", "value": s["count"], "unit": "필지", "source": src},
        {"key": "parcel.partial", "label": "일부 편입 필지수", "value": s["partial"], "unit": "필지", "source": src},
        {"key": "parcel.applied", "label": "편입면적(적용)", "value": s["applied_area"], "unit": "㎡", "source": src},
        {"key": "parcel.checks", "label": "확인 필요 항목", "value": len(res["checks"]), "unit": "건", "source": "토지조서"},
    ]
    rows = df.drop(columns=["geometry", "in_geometry", "applied"]).astype(object).where(
        df.drop(columns=["geometry", "in_geometry", "applied"]).notna(), None).to_dict("records")
    db.save_run(project_id, "parcel", {"epsg": epsg, "sliver": sliver, "boundary": str(boundary_path), "parcel": src},
                file_hash(boundary_path, parcel_path, attrs_path, zoning_path), metrics=metrics, parcels=rows,
                tables={"jimok": group(df, "jimok"), "owner": group(df, "owner_type"), "zones": res["zones"],
                        "checks": res["checks"]})
    return res
