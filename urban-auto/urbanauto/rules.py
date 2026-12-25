"""법정 기준 판정. 수치는 data/rules.json 에만 두고 코드에는 넣지 않는다."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from .errors import InputError

KINDS = ("도시개발", "정비", "산업단지")
NEAR = 0.10      # 기준의 90% 이상이면 '근접'으로 알린다(측량·구역계 조정으로 넘을 수 있음)


@lru_cache
def load() -> dict:
    return json.loads((Path(__file__).parent / "data" / "rules.json").read_text(encoding="utf-8"))


def _check_kind(kind: str) -> None:
    if kind not in KINDS:
        raise InputError(f"사업 유형은 {', '.join(KINDS)} 중 하나여야 합니다: {kind}")


def screen(kind: str, area: float, units: float | None = None, green_area: float | None = None) -> list[dict]:
    """규모 기준 이행절차 스크리닝. 최종 판단이 아니라 검토 목록을 만드는 기능이다."""
    _check_kind(kind)
    if area <= 0:
        raise InputError("사업면적은 0보다 커야 합니다.")
    out = []
    for r in load()["screening"]:
        limit = r["kinds"][kind]
        unit = "㎡" if r["basis"] == "area" else "세대"
        value = area if r["basis"] == "area" else units
        if value is None:
            status = "검토필요"
        elif value >= limit:
            status = "대상"
        elif value >= limit * (1 - NEAR):
            status = "근접"
        else:
            status = "기준미만"
        out.append({"절차": r["name"], "판정": status, "기준": f"{limit:,.0f}{unit} 이상",
                    "계획": "-" if value is None else f"{value:,.0f}{unit}", "시기": r["timing"][kind],
                    "근거": r["source"], "유의사항": r["note"]})
    s = load()["small_eia_urban"]
    eia = out[0]["판정"] == "대상"
    out.insert(1, {
        "절차": "소규모 환경영향평가", "판정": "해당없음" if eia else "검토필요",
        "기준": f"도시지역 {s['general']:,}㎡(녹지지역 {s['green']:,}㎡) 이상", "계획": f"{area:,.0f}㎡",
        "시기": "사업 승인등 전", "근거": s["source"],
        "유의사항": "환경영향평가 대상으로 판정되어 제외." if eia else s["note"]})
    return out


def park_required(kind: str, area: float, population: float, units: float) -> dict:
    """도시공원·녹지 최소 확보면적."""
    _check_kind(kind)
    park = load()["park"]
    if park[kind] is None:
        return {"required": None, "basis": "산업입지의 개발에 관한 통합지침 제14조 녹지비율표 원문 확인 필요",
                "source": "산업입지의 개발에 관한 통합지침 제14조 (국토교통부고시 제2026-360호)"}
    for b in park[kind]:
        if area >= b["min"] and (b["max"] is None or area < b["max"]):
            count = population if b["per"] == "인" else units
            by_count, by_area = count * b["m2"], area * b["pct"] / 100
            return {"required": max(by_count, by_area), "by_count": by_count, "by_area": by_area, "rule": b,
                    "basis": f"1{b['per']}당 {b['m2']}㎡와 부지면적 {b['pct']}% 중 큰 면적", "source": park["source"]}
    return {"required": 0, "basis": "별표 2 적용 규모 미만", "source": park["source"]}


def zoning_limit(zone: str) -> dict | None:
    return load()["zoning"]["limits"].get(zone.replace(" ", ""))
