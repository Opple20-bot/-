"""AutoCAD 연계(DXF). DWG는 AutoCAD에서 DXF로 저장해 사용한다."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path

import ezdxf
from ezdxf import path as dxfpath
from shapely.geometry import Polygon
from shapely.ops import unary_union

from .errors import InputError

CLOSE_TOL = 0.01      # 시종점 간격이 1cm 이내면 닫힌 것으로 본다
ARC_TOL = 0.01        # 호를 직선으로 나눌 때 허용 오차(m)


def read_polygons(path: str | Path, scale: float = 1.0) -> tuple[dict[str, list[Polygon]], list[dict]]:
    """레이어별 폴리곤과 도면 오류 목록. 오류 객체는 버리지 않고 목록으로 알려준다."""
    path = Path(path)
    if path.suffix.lower() == ".dwg":
        raise InputError("DWG는 직접 읽지 않습니다. AutoCAD에서 '다른 이름으로 저장 → DXF'로 변환하세요.")
    try:
        doc = ezdxf.readfile(path)
    except (OSError, ezdxf.DXFError) as e:
        raise InputError(f"DXF를 읽을 수 없습니다: {path.name} ({e})")
    layers: dict[str, list[Polygon]] = defaultdict(list)
    issues: list[dict] = []
    if doc.header.get("$INSUNITS", 0) not in (0, 6):
        issues.append({"구분": "단위", "레이어": "-", "내용":
                       f"도면 단위 설정값이 m가 아닙니다(INSUNITS={doc.header['$INSUNITS']}). 좌표가 m인지 면적으로 확인하세요."})
    for e in doc.modelspace().query("LWPOLYLINE POLYLINE CIRCLE ELLIPSE SPLINE"):
        layer = e.dxf.layer
        try:
            pts = [(p.x * scale, p.y * scale) for p in dxfpath.make_path(e).flattening(ARC_TOL / scale)]
        except (TypeError, ValueError, ezdxf.DXFError):
            continue
        if len(pts) < 3:
            continue
        gap = ((pts[0][0] - pts[-1][0]) ** 2 + (pts[0][1] - pts[-1][1]) ** 2) ** 0.5
        if gap > CLOSE_TOL:
            issues.append({"구분": "미폐합", "레이어": layer,
                           "내용": f"시종점 간격 {gap:.3f}m, 시작점 ({pts[0][0]:.2f}, {pts[0][1]:.2f}) — 면적에서 제외"})
            continue
        poly = Polygon(pts)
        if not poly.is_valid:
            p = poly.representative_point() if poly.area else None
            where = f"({pts[0][0]:.2f}, {pts[0][1]:.2f}) 부근" if p is None else f"({p.x:.2f}, {p.y:.2f}) 부근"
            issues.append({"구분": "자기교차", "레이어": layer, "내용": f"{where} 폴리라인이 꼬여 있음 — 면적에서 제외"})
            continue
        if poly.area > 0:
            layers[layer].append(poly)
    return dict(layers), issues


def layer_region(polys: list[Polygon], layer: str, issues: list[dict]):
    """한 레이어의 폴리곤을 하나의 영역으로 합친다. 다른 폴리곤 안에 있으면 제척(구멍)으로 보고 뺀다."""
    polys = sorted(polys, key=lambda p: -p.area)
    region = Polygon()
    for p in polys:
        inter = region.intersection(p).area if not region.is_empty else 0
        if inter >= p.area * 0.999:
            region = region.difference(p)
            issues.append({"구분": "제척", "레이어": layer, "내용": f"내부 폴리라인 {p.area:,.1f}㎡를 제척지로 보고 차감 — 의도 확인"})
        else:
            if inter > 0.01:
                issues.append({"구분": "중첩", "레이어": layer, "내용": f"같은 레이어 안에서 {inter:,.2f}㎡ 중첩 — 한 번만 산입"})
            region = unary_union([region, p])
    return region


def write_polygons(path: str | Path, groups: dict[str, list[tuple]], colors: dict[str, int]) -> None:
    """groups = {레이어: [(폴리곤, 라벨)]}. 결과를 AutoCAD에서 바로 열 수 있는 DXF로 저장."""
    doc = ezdxf.new("R2010", setup=True)
    doc.header["$INSUNITS"] = 6
    doc.styles.add("KOR", font="malgun.ttf")
    msp = doc.modelspace()
    for layer, items in groups.items():
        doc.layers.add(layer, color=colors.get(layer, 7))
        doc.layers.add(layer + "_TEXT", color=colors.get(layer, 7))
        for geom, label in items:
            for poly in getattr(geom, "geoms", [geom]):
                if poly.geom_type != "Polygon":
                    continue
                for ring in (poly.exterior, *poly.interiors):
                    msp.add_lwpolyline(list(ring.coords)[:-1], close=True, dxfattribs={"layer": layer})
            if label:
                pt = geom.representative_point()
                msp.add_text(label, height=max(1.0, geom.area ** 0.5 / 15),
                             dxfattribs={"layer": layer + "_TEXT", "style": "KOR"}).set_placement((pt.x, pt.y))
    doc.saveas(path)
