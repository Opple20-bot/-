"""P4 사업타당성: 연차별 현금흐름, NPV·IRR·수익성지수, 민감도, 차입 소요.

- 단위: 백만원. 할인 기준: 기준연도(첫 해) = 0년차, 연말 일괄 발생.
- 산출값은 재무적 수익성이다. 예비타당성조사의 경제성 B/C(사회적 편익·비용)와 다르다.
- 부가가치세·법인세·보유세는 자동 반영하지 않는다. 필요하면 비용 항목으로 넣는다.
"""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.utils import get_column_letter as L

from . import xl
from .db import Database
from .errors import InputError


def npv(rate: float, flows: list[float]) -> float:
    return sum(f / (1 + rate) ** t for t, f in enumerate(flows))


def irr(flows: list[float]) -> float | None:
    """부호가 바뀌지 않으면 None. 이분법이라 발산하지 않는다."""
    if not (any(f > 0 for f in flows) and any(f < 0 for f in flows)):
        return None
    lo, hi = -0.99, 10.0
    f_lo, f_hi = npv(lo, flows), npv(hi, flows)
    if f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2
        f_mid = npv(mid, flows)
        if f_lo * f_mid <= 0:
            hi = mid
        else:
            lo, f_lo = mid, f_mid
    return (lo + hi) / 2


def _schedule(item: dict, years: list[int]) -> list[float]:
    sch = {int(k): float(v) for k, v in item["schedule"].items()}
    if bad := [y for y in sch if y not in years]:
        raise InputError(f"{item['name']}: 사업기간({years[0]}~{years[-1]}) 밖의 연도 {bad}")
    if any(v < 0 for v in sch.values()) or abs(sum(sch.values()) - 1) > 1e-6:
        raise InputError(f"{item['name']}: 연차별 비율의 합이 100%가 아닙니다({sum(sch.values()):.1%}).")
    return [sch.get(y, 0.0) for y in years]


def calculate(cfg: dict, areas: dict[str, float] | None = None) -> dict:
    """cfg = {base_year, end_year, discount_rate, revenues[], costs[], loan?}

    revenues: {name, area|landuse, unit_price(원/㎡)} 또는 {name, amount(백만원)}, schedule
    costs:    {name, amount} | {name, area, unit_price} | {name, pct, of: '매출' | [비용명]}, schedule
    """
    years = list(range(int(cfg["base_year"]), int(cfg["end_year"]) + 1))
    rate = float(cfg["discount_rate"])
    if len(years) < 2 or not -0.5 < rate < 1:
        raise InputError("사업기간은 2년 이상, 할인율은 소수(예: 0.045)로 입력하세요.")
    amounts: dict[str, float] = {}

    def amount(it: dict, revenue_total: float | None) -> float:
        if "pct" in it:
            base = it["of"]
            if base == "매출":
                if revenue_total is None:
                    raise InputError(f"{it['name']}: 매출 항목은 비율로 정의할 수 없습니다.")
                return revenue_total * it["pct"]
            missing = [b for b in base if b not in amounts]
            if missing:
                raise InputError(f"{it['name']}: 기준 비용 {missing}은 이 항목보다 먼저 입력해야 합니다.")
            return sum(amounts[b] for b in base) * it["pct"]
        if it.get("amount") is not None:
            return float(it["amount"])
        area = it.get("area")
        if area is None:
            if it.get("landuse") not in (areas or {}):
                raise InputError(f"{it['name']}: 면적이 없습니다. area를 넣거나 landuse에 토지이용계획의 용지명을 쓰세요.")
            area = areas[it["landuse"]]
        return float(area) * float(it["unit_price"]) / 1e6

    def build(items, revenue_total):
        rows = []
        for it in items:
            a = amount(it, revenue_total)
            if it["name"] in amounts:
                raise InputError(f"항목 이름이 중복됩니다: {it['name']}")
            amounts[it["name"]] = a
            s = _schedule(it, years)
            rows.append({**it, "area": it.get("area") if it.get("area") is not None else (areas or {}).get(it.get("landuse")),
                         "direct": it.get("amount") is not None, "amount": a, "weights": s, "flow": [a * w for w in s]})
        return rows

    revenues = build(cfg["revenues"], None)
    rev_total = sum(r["amount"] for r in revenues)
    costs = build(cfg["costs"], rev_total)
    if not revenues or not costs:
        raise InputError("수입과 비용 항목이 각각 1개 이상 필요합니다.")
    rev = [sum(r["flow"][t] for r in revenues) for t in range(len(years))]
    cost = [sum(c["flow"][t] for c in costs) for t in range(len(years))]
    net = [a - b for a, b in zip(rev, cost)]
    cum, acc = [], 0.0
    for n in net:
        acc += n
        cum.append(acc)
    pv_r, pv_c = npv(rate, rev), npv(rate, cost)
    if pv_c <= 0 or pv_r <= 0:
        raise InputError("수입 또는 비용의 현재가치가 0 이하입니다.")
    signs = [n > 0 for n in net if abs(n) > 1e-9]
    changes = sum(a != b for a, b in zip(signs, signs[1:]))
    payback = next((years[t] for t in range(len(years)) if cum[t] >= 0 and all(c >= 0 for c in cum[t:]) and min(cum) < 0), None)
    res = {"years": years, "rate": rate, "revenues": revenues, "costs": costs, "rev": rev, "cost": cost, "net": net,
           "cum": cum, "summary": {
               "revenue": rev_total, "cost": sum(cost), "profit": sum(net), "margin": sum(net) / rev_total,
               "npv": pv_r - pv_c, "irr": irr(net), "pi": pv_r / pv_c, "peak": -min(0.0, *cum), "payback": payback,
               "breakeven": pv_c / pv_r - 1, "irr_multiple": changes > 1},
           "pv_r": pv_r, "pv_c": pv_c}
    if cfg.get("loan"):
        res["loan"] = financing(net, float(cfg["loan"].get("equity", 0)), float(cfg["loan"]["rate"]))
    return res


def financing(net: list[float], equity: float, rate: float) -> dict:
    """자기자본을 먼저 쓰고 부족분을 차입, 여유자금으로 즉시 상환. 이자는 기초잔액 기준."""
    cash, debt, rows, total = equity, 0.0, [], 0.0
    for n in net:
        opening = debt
        interest = debt * rate
        total += interest
        cash += n - interest
        if cash < 0:
            debt, cash = debt - cash, 0.0
        else:
            repay = min(cash, debt)
            debt, cash = debt - repay, cash - repay
        rows.append({"opening": opening, "interest": interest, "debt": debt, "cash": cash})
    return {"rows": rows, "interest": total, "peak_debt": max(r["debt"] for r in rows), "end_debt": debt,
            "end_cash": cash, "equity": equity, "rate": rate, "profit_after": cash - debt - equity}


STEPS = [-0.2, -0.1, -0.05, 0.0, 0.05, 0.1, 0.2]


def sensitivity(res: dict, steps=STEPS) -> list[dict]:
    """수입·비용 전체가 일률로 변할 때의 NPV."""
    return [{"비용 변동": c, **{f"{r:+.0%}": res["pv_r"] * (1 + r) - res["pv_c"] * (1 + c) for r in steps}} for c in steps]


def delay(res: dict, years=(0, 1, 2, 3)) -> list[dict]:
    """비용은 그대로 두고 수입만 늦어질 때."""
    return [{"지연": k, "npv": res["pv_r"] / (1 + res["rate"]) ** k - res["pv_c"], "irr": irr(
        [(res["rev"][t - k] if 0 <= t - k < len(res["rev"]) else 0) - (res["cost"][t] if t < len(res["cost"]) else 0)
         for t in range(len(res["rev"]) + k)])} for k in years]


def export(res: dict, path: Path, name: str) -> None:
    years, n = res["years"], len(res["years"])
    wb = Workbook()
    ws0, ws = wb.active, wb.create_sheet("현금흐름")
    ws0.title = "요약"
    r = xl.title(ws, f"연차별 현금흐름 — {name}", "단위: 백만원 · 파란 글자는 입력값(금액·비율), 검은 글자는 수식")
    xl.put(ws, r, 1, "할인율")
    xl.put(ws, r, 2, res["rate"], "0.00%", "input")
    rate = f"$B${r}"
    r += 2
    F0 = 6 + n      # 금액 열 시작. 왼쪽은 산식·비율, 오른쪽은 연차별 금액
    xl.header(ws, r, ["항목", "면적(㎡)", "단가(원/㎡)", "비율·기준", "총액", *[f"{y} 비율" for y in years], *map(str, years)])
    ws.row_dimensions[r].height = 30
    col = lambda t: L(F0 + t)
    where: dict[str, int] = {}

    def block(title, rows, total_label, rev_total_cell=None):
        nonlocal r
        r += 1
        for j in range(1, F0 + n):
            xl.put(ws, r, j, title if j == 1 else None, kind="total")
        a = r + 1
        for it in rows:
            r += 1
            where[it["name"]] = r
            xl.put(ws, r, 1, it["name"])
            for j in (2, 3, 4):
                xl.put(ws, r, j, None)
            if "pct" in it:
                base = rev_total_cell if it["of"] == "매출" else "(" + "+".join(f"E{where[b]}" for b in it["of"]) + ")"
                xl.put(ws, r, 4, it["pct"], "0.0%", "input")
                xl.put(ws, r, 5, f"={base}*D{r}", "#,##0", "formula")
            elif it["direct"]:
                xl.put(ws, r, 5, it["amount"], "#,##0", "input")
            else:
                xl.put(ws, r, 2, round(it["area"], 2), "#,##0.0", "input")
                xl.put(ws, r, 3, it["unit_price"], "#,##0", "input")
                xl.put(ws, r, 5, f"=B{r}*C{r}/1000000", "#,##0", "formula")
            for t, w in enumerate(it["weights"]):
                xl.put(ws, r, 6 + t, w or None, "0%", "input")
                xl.put(ws, r, F0 + t, f"=$E{r}*{L(6 + t)}{r}", "#,##0", "formula")
        b = r
        r += 1
        for j in range(1, F0 + n):
            xl.put(ws, r, j, total_label if j == 1 else None, kind="total")
        for c in ["E", *map(col, range(n))]:
            ws[f"{c}{r}"].value, ws[f"{c}{r}"].number_format = f"=SUM({c}{a}:{c}{b})", "#,##0"
        return r

    rr = block("수입", res["revenues"], "수입 합계")
    cr = block("비용", res["costs"], "비용 합계", f"E{rr}")
    nr, ar = cr + 1, cr + 2
    for row, label in ((nr, "순현금흐름"), (ar, "누적")):
        for j in range(1, F0 + n):
            xl.put(ws, row, j, label if j == 1 else None, kind="total")
        for t in range(n):
            f = f"={col(t)}{rr}-{col(t)}{cr}" if row == nr else \
                f"={col(t)}{nr}" + (f"+{col(t - 1)}{ar}" if t else "")
            ws[f"{col(t)}{row}"].value, ws[f"{col(t)}{row}"].number_format = f, "#,##0;[Red]-#,##0"
    ws[f"E{nr}"].value, ws[f"E{nr}"].number_format = f"=E{rr}-E{cr}", "#,##0;[Red]-#,##0"
    pv = lambda row: f"현금흐름!{col(0)}{row}+NPV(현금흐름!{rate},현금흐름!{col(1)}{row}:{col(n - 1)}{row})"
    xl.widths(ws, [24, 12, 13, 10, 12] + [8] * n + [11] * n)
    xl.page(ws)
    ws.freeze_panes = ws.cell(7, 2)

    r = xl.title(ws0, f"사업성 분석 요약 — {name}",
                 "재무적 수익성 기준(세전·VAT 제외). 예비타당성조사의 경제성 B/C와 다른 지표다.")
    xl.header(ws0, r, ["지표", "값", "단위", "산식"])
    net = f"현금흐름!{col(0)}{nr}:{col(n - 1)}{nr}"
    rows = [("총수입", f"=현금흐름!E{rr}", "#,##0", "백만원", "분양·매각 수입 합계"),
            ("총비용", f"=현금흐름!E{cr}", "#,##0", "백만원", "금융비용 제외"),
            ("사업수지", "=B5-B6", "#,##0;[Red]-#,##0", "백만원", "총수입 − 총비용"),
            ("수입 현재가치", "=" + pv(rr), "#,##0", "백만원", f"{years[0]}년을 0년차로 할인"),
            ("비용 현재가치", "=" + pv(cr), "#,##0", "백만원", f"{years[0]}년을 0년차로 할인"),
            ("NPV", "=B8-B9", "#,##0;[Red]-#,##0", "백만원", "수입 현재가치 − 비용 현재가치"),
            ("IRR", f'=IFERROR(IRR({net}),"산출 불가")', "0.00%", "-", "NPV를 0으로 만드는 할인율"),
            ("수익성지수(PI)", "=B8/B9", "0.000", "-", "수입 현재가치 ÷ 비용 현재가치"),
            ("최대 누적 소요자금", f"=-MIN(0,현금흐름!{col(0)}{ar}:{col(n - 1)}{ar})", "#,##0", "백만원", "누적 현금흐름의 최저점"),
            ("손익분기 수입 변동률", "=B9/B8-1", "+0.0%;-0.0%", "-", "NPV가 0이 되는 수입 변동 폭")]
    for i, (a, f, fmt, u, d) in enumerate(rows, r + 1):
        xl.put(ws0, i, 1, a)
        xl.put(ws0, i, 2, f, fmt, "formula")
        xl.put(ws0, i, 3, u)
        xl.put(ws0, i, 4, d)
    xl.widths(ws0, [24, 18, 10, 46])
    xl.page(ws0, landscape=False)

    ws = wb.create_sheet("민감도")
    r = xl.title(ws, "NPV 민감도 (백만원)", "행: 비용 변동률, 열: 수입 변동률. 수입·비용 전체가 일률로 변한다고 가정")
    xl.header(ws, r, ["비용 ＼ 수입", *[""] * len(STEPS)])
    for j, s in enumerate(STEPS, 2):
        xl.put(ws, r, j, s, "+0%;-0%;0%", "input")
    for i, c in enumerate(STEPS, r + 1):
        xl.put(ws, i, 1, c, "+0%;-0%;0%", "input")
        for j in range(2, len(STEPS) + 2):
            xl.put(ws, i, j, f"=요약!$B$8*(1+{L(j)}${r})-요약!$B$9*(1+$A{i})", "#,##0;[Red]-#,##0", "formula")
    r += len(STEPS) + 2
    xl.header(ws, r, ["수입 지연(년)", "NPV"])
    for k in (0, 1, 2, 3):
        r += 1
        xl.put(ws, r, 1, k, "0", "input")
        xl.put(ws, r, 2, f"=요약!$B$8/(1+현금흐름!{rate})^A{r}-요약!$B$9", "#,##0;[Red]-#,##0", "formula")
    xl.widths(ws, [16] + [13] * len(STEPS))
    xl.page(ws)

    if "loan" in res:
        ln = res["loan"]
        ws = wb.create_sheet("자금조달")
        r = xl.title(ws, "차입 소요와 이자(단순 모형)", "자기자본 우선 투입 → 부족분 차입 → 여유자금 즉시 상환. 이자는 기초잔액 × 금리")
        xl.put(ws, r, 1, "자기자본"); xl.put(ws, r, 2, ln["equity"], "#,##0", "input")
        xl.put(ws, r + 1, 1, "차입금리"); xl.put(ws, r + 1, 2, ln["rate"], "0.00%", "input")
        eq, lr = f"$B${r}", f"$B${r + 1}"
        r += 3
        xl.header(ws, r, ["구분", *map(str, years)])
        lab = ["순현금흐름", "기초 차입잔액", "이자", "기말 차입잔액", "기말 현금"]
        base = r
        for k, a in enumerate(lab, 1):
            xl.put(ws, base + k, 1, a)
        for t in range(n):
            c, p = L(2 + t), L(1 + t)
            avail = f"({eq if t == 0 else f'{p}{base + 5}'}+{c}{base + 1}-{c}{base + 3}-{c}{base + 2})"
            for k, f in enumerate([f"=현금흐름!{col(t)}{nr}", "=0" if t == 0 else f"={p}{base + 4}",
                                   f"={c}{base + 2}*{lr}", f"=MAX(0,-{avail})", f"=MAX(0,{avail})"], 1):
                xl.put(ws, base + k, 2 + t, f, "#,##0;[Red]-#,##0", "formula")
        e = L(1 + n)
        for k, (a, f) in enumerate([("총이자", f"=SUM(B{base + 3}:{e}{base + 3})"), ("최대 차입잔액", f"=MAX(B{base + 4}:{e}{base + 4})"),
                                    ("이자 차감 후 사업수지", f"={e}{base + 5}-{e}{base + 4}-{eq}")], base + 7):
            xl.put(ws, k, 1, a, kind="total")
            xl.put(ws, k, 2, None, kind="total")
            ws.cell(k, 2).value, ws.cell(k, 2).number_format = f, "#,##0;[Red]-#,##0"
        xl.widths(ws, [24] + [13] * n)
        xl.page(ws)
    wb.save(path)


def run(db: Database, project_id: int, out: Path, cfg: dict, scenario: str = "기본") -> dict:
    areas = {}
    lu = db.latest(project_id, "landuse", cfg.get("landuse_scenario"))
    if lu:
        areas = {r["name"]: r["area"] for r in lu["tables"]["rows"]}
    res = calculate(cfg, areas)
    export(res, out / "4_사업타당성.xlsx", scenario)
    s = res["summary"]
    src = f"사업타당성 {scenario}(할인율 {res['rate']:.2%})"
    m = [("revenue", "총수입", s["revenue"], "백만원"), ("cost", "총비용", s["cost"], "백만원"),
         ("profit", "사업수지", s["profit"], "백만원"), ("margin", "수입 대비 수익률", s["margin"] * 100, "%"),
         ("npv", "NPV", s["npv"], "백만원"), ("irr", "IRR", None if s["irr"] is None else s["irr"] * 100, "%"),
         ("pi", "수익성지수(PI)", s["pi"], ""), ("peak", "최대 누적 소요자금", s["peak"], "백만원"),
         ("payback", "투자금 회수연도", s["payback"], "년"), ("breakeven", "손익분기 수입 변동률", s["breakeven"] * 100, "%"),
         ("rate", "할인율", res["rate"] * 100, "%")]
    if "loan" in res:
        m += [("interest", "총이자", res["loan"]["interest"], "백만원"),
              ("peak_debt", "최대 차입잔액", res["loan"]["peak_debt"], "백만원"),
              ("profit_after", "이자 차감 후 사업수지", res["loan"]["profit_after"], "백만원")]
    db.save_run(project_id, "feasibility", cfg, scenario=scenario,
                metrics=[{"key": f"fs.{k}", "label": a, "value": v, "unit": u, "source": src} for k, a, v, u in m],
                tables={"flow": [{"year": y, "rev": a, "cost": b, "net": c, "cum": d} for y, a, b, c, d in
                                 zip(res["years"], res["rev"], res["cost"], res["net"], res["cum"])],
                        "sensitivity": sensitivity(res), "delay": delay(res),
                        "items": [{"구분": g, "항목": i["name"], "금액": i["amount"]} for g, it in
                                  (("수입", res["revenues"]), ("비용", res["costs"])) for i in it]})
    return res
