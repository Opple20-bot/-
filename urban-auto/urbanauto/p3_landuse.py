"""P3 토지이용계획: 면적표·세대수·인구 산정, 법정 기준 검토, 대안 비교."""
from __future__ import annotations

import math
from pathlib import Path

from openpyxl import Workbook

from . import cad, rules, xl
from .db import Database, file_hash
from .errors import InputError

TOL = 1.0      # 구역면적과 용지 합계의 허용 차이(㎡)


def areas_from_dxf(path, boundary_layer: str, layer_map: dict[str, str], scale: float = 1.0) -> dict:
    """DXF 레이어별 구적. 용지끼리의 중첩과 구역계 대비 누락을 함께 검사한다."""
    layers, issues = cad.read_polygons(path, scale)
    if boundary_layer not in layers:
        raise InputError(f"구역계 레이어 '{boundary_layer}'가 없습니다. 있는 레이어: {', '.join(layers) or '없음'}")
    regions = {n: cad.layer_region(layers[n], n, issues) for n in layer_map if n in layers}
    for n in layer_map:
        if n not in layers:
            issues.append({"구분": "레이어 없음", "레이어": n, "내용": "닫힌 폴리라인이 없어 면적 0으로 처리"})
    boundary = cad.layer_region(layers[boundary_layer], boundary_layer, issues)
    names = list(regions)
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            ov = regions[a].intersection(regions[b]).area
            if ov > 0.01:
                issues.append({"구분": "용지 중첩", "레이어": f"{a} / {b}", "내용": f"{ov:,.2f}㎡ 중첩"})
    used = cad.unary_union(list(regions.values()))
    if (gap := boundary.difference(used).area) > 0.01:
        issues.append({"구분": "용지 누락", "레이어": boundary_layer, "내용": f"용지가 지정되지 않은 면적 {gap:,.2f}㎡"})
    if (outside := used.difference(boundary).area) > 0.01:
        issues.append({"구분": "구역 이탈", "레이어": "-", "내용": f"구역계 밖으로 나간 면적 {outside:,.2f}㎡"})
    areas: dict[str, float] = {}
    for n, use in layer_map.items():
        areas[use] = areas.get(use, 0) + (regions[n].area if n in regions else 0)
    return {"boundary": boundary.area, "areas": areas, "issues": issues}


def calculate(kind: str, total_area: float, items: list[dict]) -> dict:
    """items: {name, group, area, zone?, far?, gfa_per_unit?, units?, hh_size?, park?}

    세대수 = 용지면적 × 용적률 ÷ 세대당 지상연면적 (소수점 이하 버림). units를 주면 그 값을 쓴다.
    """
    rules._check_kind(kind)
    if total_area <= 0 or not items:
        raise InputError("구역면적과 용지 목록이 필요합니다.")
    rows, checks = [], []
    names = [i.get("name") for i in items]
    if len(set(names)) != len(names) or not all(names):
        raise InputError("용지 이름이 비었거나 중복됩니다.")
    for it in items:
        area, far = float(it["area"]), it.get("far")
        if area < 0:
            raise InputError(f"{it['name']}: 면적이 음수입니다.")
        gfa = area * far / 100 if far else 0.0
        units = it.get("units")
        if units is None:
            per = it.get("gfa_per_unit")
            if per is not None and (per <= 0 or not far):
                raise InputError(f"{it['name']}: 세대수를 계산하려면 용적률과 0보다 큰 세대당 연면적이 필요합니다.")
            units = math.floor(gfa / per + 1e-9) if per else 0
        if units and not it.get("hh_size"):
            raise InputError(f"{it['name']}: 세대당 인구(hh_size)를 입력하세요.")
        rows.append({**it, "area": area, "ratio": area / total_area, "gfa": gfa, "units": units,
                     "population": units * it.get("hh_size", 0)})
        if far:
            lim = rules.zoning_limit(it.get("zone", ""))
            if lim is None:
                checks.append({"항목": f"용적률({it['name']})", "계획": f"{far:g}%", "기준": "-", "판정": "검토필요",
                               "근거": "용도지역을 지정하면 상한을 검토한다"})
            else:
                checks.append({"항목": f"용적률({it['name']})", "계획": f"{far:g}%",
                               "기준": f"{it['zone']} {lim['far_max']}% 이하",
                               "판정": "부적합" if far > lim["far_max"] else "적합",
                               "근거": rules.load()["zoning"]["far_source"] + " · 조례 상한 별도 확인"})
    total = sum(r["area"] for r in rows)
    units, pop = sum(r["units"] for r in rows), sum(r["population"] for r in rows)
    park = sum(r["area"] for r in rows if r.get("park"))
    checks.insert(0, {"항목": "면적 합계", "계획": f"{total:,.1f}㎡", "기준": f"구역면적 {total_area:,.1f}㎡",
                      "판정": "적합" if abs(total - total_area) <= TOL else "부적합", "근거": f"허용 차이 {TOL:g}㎡"})
    req = rules.park_required(kind, total_area, pop, units)
    checks.insert(1, {"항목": "공원·녹지 확보", "계획": f"{park:,.1f}㎡",
                      "기준": req["basis"] + ("" if not req["required"] else f" = {req['required']:,.1f}㎡"),
                      "판정": "원문확인" if req["required"] is None else "적합" if park >= req["required"] else "부적합",
                      "근거": req["source"]})
    return {"rows": rows, "checks": checks, "park_required": req,
            "summary": {"total": total_area, "sum": total, "units": units, "population": pop, "park": park,
                        "gfa": sum(r["gfa"] for r in rows),
                        "density": pop / (total_area / 10_000)}}


def export(path: Path, kind: str, total_area: float, scenarios: dict[str, dict], issues: list[dict]) -> None:
    wb = Workbook()
    cmp = wb.active
    cmp.title = "대안비교"
    refs = {}
    for name, res in scenarios.items():
        ws = wb.create_sheet(("계획_" + name)[:31])
        r = xl.title(ws, f"토지이용계획표 — {name}", f"{kind} · 파란 글자는 입력값, 검은 글자는 수식")
        xl.put(ws, r, 1, "구역면적(㎡)")
        xl.put(ws, r, 2, round(total_area, 2), "#,##0.0", "input")
        area_cell = f"$B${r}"
        r += 2
        xl.header(ws, r, ["용지", "구분", "용도지역", "면적(㎡)", "구성비", "용적률(%)", "연면적(㎡)", "세대당 연면적(㎡)",
                          "세대수", "세대당 인구", "계획인구", "공원·녹지"])
        a = r + 1
        for i, x in enumerate(res["rows"], a):
            xl.put(ws, i, 1, x["name"])
            xl.put(ws, i, 2, x.get("group", ""))
            xl.put(ws, i, 3, x.get("zone", ""))
            xl.put(ws, i, 4, round(x["area"], 2), "#,##0.0", "input")
            xl.put(ws, i, 5, f"=D{i}/{area_cell}", "0.0%", "formula")
            xl.put(ws, i, 6, x.get("far"), "0.0", "input")
            xl.put(ws, i, 7, f"=D{i}*F{i}/100", "#,##0", "formula")
            xl.put(ws, i, 8, x.get("gfa_per_unit"), "0.0", "input")
            if x.get("gfa_per_unit") and items_units_auto(x):
                xl.put(ws, i, 9, f"=INT(G{i}/H{i}+0.000000001)", "#,##0", "formula")
            else:
                xl.put(ws, i, 9, x["units"], "#,##0", "input")
            xl.put(ws, i, 10, x.get("hh_size"), "0.00", "input")
            xl.put(ws, i, 11, f"=I{i}*J{i}", "#,##0", "formula")
            xl.put(ws, i, 12, "Y" if x.get("park") else "", kind="input")
        b = a + len(res["rows"]) - 1
        t = b + 1
        for j in range(1, 13):
            xl.put(ws, t, j, "합계" if j == 1 else None, kind="total")
        for c, f in (("D", "#,##0.0"), ("E", "0.0%"), ("G", "#,##0"), ("I", "#,##0"), ("K", "#,##0")):
            ws[f"{c}{t}"].value, ws[f"{c}{t}"].number_format = f"=SUM({c}{a}:{c}{b})", f
        sh = f"'{ws.title}'!"
        refs[name] = {"합계 면적(㎡)": (f"={sh}D{t}", "#,##0.0"), "세대수": (f"={sh}I{t}", "#,##0"),
                      "계획인구(인)": (f"={sh}K{t}", "#,##0"), "인구밀도(인/ha)": (f"={sh}K{t}/{sh}{area_cell}*10000", "0.0"),
                      "연면적(㎡)": (f"={sh}G{t}", "#,##0"),
                      "공원·녹지(㎡)": (f'=SUMIF({sh}L{a}:L{b},"Y",{sh}D{a}:D{b})', "#,##0.0"),
                      "공원·녹지율": (f'=SUMIF({sh}L{a}:L{b},"Y",{sh}D{a}:D{b})/{sh}{area_cell}', "0.0%")}
        r = t + 2
        ws.cell(r, 1, "법정 기준 검토 (작성 시점 값 — 면적을 고치면 프로그램을 다시 실행)")
        r += 1
        cols = ["항목", "계획", "기준", "판정", "근거"]
        spans = [(1, 1), (2, 3), (4, 7), (8, 8), (9, 12)]
        for c, (s0, s1) in zip(cols, spans):
            for j in range(s0, s1 + 1):
                xl.put(ws, r, j, c if j == s0 else None, kind="total")
            if s1 > s0:
                ws.merge_cells(start_row=r, end_row=r, start_column=s0, end_column=s1)
        for ck in res["checks"]:
            r += 1
            for c, (s0, s1) in zip(cols, spans):
                for j in range(s0, s1 + 1):
                    xl.put(ws, r, j, ck[c] if j == s0 else None, wrap=True)
                if s1 > s0:
                    ws.merge_cells(start_row=r, end_row=r, start_column=s0, end_column=s1)
            ws.row_dimensions[r].height = 32
        xl.widths(ws, [24, 12, 17, 14, 9, 10, 13, 13, 10, 10, 11, 10])
        xl.page(ws)
        ws.page_setup.fitToHeight = 1

    r = xl.title(cmp, "대안 비교", f"{kind} · 구역면적 {total_area:,.1f}㎡")
    xl.header(cmp, r, ["지표", *scenarios])
    for label in next(iter(refs.values())):
        r += 1
        xl.put(cmp, r, 1, label)
        for j, n in enumerate(scenarios, 2):
            f, fmt = refs[n][label]
            xl.put(cmp, r, j, f, fmt, "formula")
    r += 1
    xl.put(cmp, r, 1, "부적합 항목 수")
    for j, res in enumerate(scenarios.values(), 2):
        xl.put(cmp, r, j, sum(c["판정"] == "부적합" for c in res["checks"]), "0")
    xl.widths(cmp, [24] + [18] * len(scenarios))
    xl.page(cmp)

    if issues:
        ws = wb.create_sheet("도면점검")
        r = xl.title(ws, "DXF 도면 점검 결과", "면적에 영향을 주는 오류 목록")
        xl.header(ws, r, ["구분", "레이어", "내용"])
        for i in issues:
            r += 1
            for j, k in enumerate(("구분", "레이어", "내용"), 1):
                xl.put(ws, r, j, i[k])
        xl.widths(ws, [14, 30, 80])
        xl.page(ws, repeat_row=4)
    wb.save(path)


def items_units_auto(x: dict) -> bool:
    return x["units"] == math.floor(x["gfa"] / x["gfa_per_unit"] + 1e-9)


def run(db: Database, project_id: int, out: Path, kind: str, scenarios: dict[str, list[dict]],
        total_area: float | None = None, dxf: dict | None = None) -> dict:
    """dxf = {path, boundary_layer, layers:{레이어: 용지명}, scale?}. 용지에 area가 없으면 DXF 구적값을 쓴다."""
    measured, issues = {}, []
    if dxf:
        m = areas_from_dxf(dxf["path"], dxf["boundary_layer"], dxf["layers"], dxf.get("scale", 1.0))
        measured, issues = m["areas"], m["issues"]
        total_area = total_area or m["boundary"]
    if not total_area:
        raise InputError("구역면적(total_area) 또는 DXF가 필요합니다.")
    results = {}
    for name, items in scenarios.items():
        filled = []
        for it in items:
            if it.get("area") is None:
                if it["name"] not in measured:
                    raise InputError(f"[{name}] '{it['name']}' 면적이 없고 DXF 레이어 연결도 없습니다.")
                it = {**it, "area": measured[it["name"]]}
            filled.append(it)
        results[name] = calculate(kind, total_area, filled)
    export(out / "3_토지이용계획.xlsx", kind, total_area, results, issues)
    h = file_hash(dxf["path"]) if dxf else ""
    for name, res in results.items():
        s = res["summary"]
        src = f"토지이용계획 {name}"
        m = [("area", "구역면적", s["total"], "㎡"), ("units", "세대수", s["units"], "세대"),
             ("population", "계획인구", s["population"], "인"), ("density", "인구밀도", s["density"], "인/ha"),
             ("park", "공원·녹지", s["park"], "㎡"), ("park_ratio", "공원·녹지율", s["park"] / s["total"] * 100, "%"),
             ("gfa", "연면적", s["gfa"], "㎡")]
        db.save_run(project_id, "landuse", {"kind": kind, "scenarios": list(scenarios), "items": scenarios[name]}, h, name,
                    [{"key": f"landuse.{k}", "label": lb, "value": v, "unit": u, "source": src} for k, lb, v, u in m],
                    {"rows": res["rows"], "checks": res["checks"], "issues": issues})
    return {"scenarios": results, "issues": issues}
