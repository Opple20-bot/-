"""P5 보고서: DB의 최신 산출값으로 A4 가로 PPT를 만든다. 표와 차트는 PowerPoint에서 편집할 수 있는 개체다."""
from __future__ import annotations

from pathlib import Path

from pptx import Presentation
from pptx.chart.data import CategoryChartData
from pptx.dml.color import RGBColor
from pptx.enum.chart import XL_CHART_TYPE, XL_LEGEND_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Cm, Emu, Pt

from .db import Database
from .errors import InputError

FONT = "맑은 고딕"
NAVY, INK, GRAY, LINE = (RGBColor(0x1F, 0x3A, 0x5F), RGBColor(0x22, 0x28, 0x30), RGBColor(0x5B, 0x65, 0x70),
                         RGBColor(0xBF, 0xC5, 0xCC))
PALE, WARN, ACCENT = RGBColor(0xEE, 0xF2, 0xF6), RGBColor(0xB4, 0x3A, 0x2E), RGBColor(0xC7, 0x7D, 0x2B)
W, H, M = Cm(29.7), Cm(21.0), Cm(1.6)


def _run(p, text, size, bold=False, color=INK):
    r = p.add_run()
    r.text = str(text)
    f = r.font
    f.size, f.bold, f.name, f.color.rgb = Pt(size), bold, FONT, color
    ea = r._r.get_or_add_rPr().makeelement(qn("a:ea"), {"typeface": FONT})      # 한글 글꼴 지정
    r._r.get_or_add_rPr().append(ea)


def _text(slide, x, y, w, h, text, size, bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP):
    tf = slide.shapes.add_textbox(x, y, w, h).text_frame
    tf.word_wrap, tf.vertical_anchor = True, anchor
    tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
    for i, line in enumerate(str(text).split("\n")):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment, p.space_after = align, Pt(4)
        _run(p, line, size, bold, color)


def _table(slide, x, y, w, cols, rows, weights, size=10, row_h=0.72, aligns=None):
    shape = slide.shapes.add_table(len(rows) + 1, len(cols), x, y, w, Cm(row_h * (len(rows) + 1)))
    t = shape.table
    shape._element.graphic.graphicData.tbl.tblPr.set("bandRow", "0")
    for j, k in enumerate(weights):
        t.columns[j].width = Emu(int(w * k / sum(weights)))
    for i, row in enumerate([cols, *rows]):
        t.rows[i].height = Cm(row_h)
        last = i == len(rows) and str(row[0]).startswith("합계")
        for j, v in enumerate(row):
            c = t.cell(i, j)
            c.margin_left = c.margin_right = Cm(0.18)
            c.margin_top = c.margin_bottom = Cm(0.05)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.fill.solid()
            c.fill.fore_color.rgb = NAVY if i == 0 else PALE if last else RGBColor(255, 255, 255)
            p = c.text_frame.paragraphs[0]
            p.alignment = PP_ALIGN.CENTER if i == 0 else (aligns[j] if aligns else PP_ALIGN.LEFT)
            bad = v in ("부적합", "대상")
            _run(p, v, size, i == 0 or last or bad, RGBColor(255, 255, 255) if i == 0 else WARN if bad else INK)
            tcPr = c._tc.get_or_add_tcPr()
            for tag in ("a:lnT", "a:lnB"):      # 가로 괘선만 사용
                ln = tcPr.makeelement(qn(tag), {"w": "6350"})
                fill = ln.makeelement(qn("a:solidFill"), {})
                fill.append(fill.makeelement(qn("a:srgbClr"), {"val": str(LINE)}))
                ln.append(fill)
                tcPr.insert(0 if tag == "a:lnT" else 1, ln)


def _style_chart(chart, legend=True, size=10):
    chart.font.size, chart.font.name = Pt(size), FONT
    chart.has_legend = legend
    if legend:
        chart.legend.position, chart.legend.include_in_layout = XL_LEGEND_POSITION.BOTTOM, False


class Deck:
    def __init__(self, project: str, template: str | Path | None = None):
        self.prs = Presentation(str(template)) if template else Presentation()
        if not template:
            self.prs.slide_width, self.prs.slide_height = W, H
        self.w, self.h = self.prs.slide_width, self.prs.slide_height
        # 빈 레이아웃: 자리표시자가 가장 적은 것을 쓴다(회사 양식에도 적용 가능)
        self.layout = min(self.prs.slide_layouts, key=lambda x: len(x.placeholders))
        self.project, self.no = project, 0

    def slide(self, section: str, headline: str, source: str):
        s = self.prs.slides.add_slide(self.layout)
        for ph in list(s.placeholders):
            ph._element.getparent().remove(ph._element)
        self.no += 1
        _text(s, M, Cm(1.0), Cm(18), Cm(0.6), section, 11, True, GRAY)
        _text(s, M, Cm(1.7), self.w - 2 * M, Cm(1.6), headline, 19, True, NAVY)
        _text(s, M, self.h - Cm(1.25), self.w - 2 * M - Cm(2), Cm(0.6), f"자료: {source}", 9, color=GRAY)
        _text(s, self.w - M - Cm(2), self.h - Cm(1.25), Cm(2), Cm(0.6), self.no, 9, color=GRAY, align=PP_ALIGN.RIGHT)
        return s


R, C, LFT = PP_ALIGN.RIGHT, PP_ALIGN.CENTER, PP_ALIGN.LEFT


def _josa(word: str, pair: str = "이가") -> str:
    """받침 유무에 맞는 조사를 붙인다. 숫자로 끝나면 한글 읽기의 받침을 따른다."""
    ch = word.rstrip(")")[-1:]
    if ch.isdigit():
        final = ch in "013678"
    else:
        final = "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 > 0
    return word + pair[0 if final else 1]


def _eok(v):      # 백만원 → 억원
    return "산출 불가" if v is None else f"{v / 100:,.0f}억원"


def _top(rows: list[dict], key: str, n: int = 8) -> list[dict]:
    if len(rows) <= n:
        return rows
    rest = rows[n - 1:]
    return rows[:n - 1] + [{key: f"기타({len(rest)}종)", "필지수": sum(r["필지수"] for r in rest),
                            "면적": sum(r["면적"] for r in rest), "비율": sum(r["비율"] for r in rest)}]


def build(db: Database, project_id: int, name: str, path: Path, scenario: str | None = None,
          template: str | Path | None = None, narrative: str = "") -> dict:
    pc = db.latest(project_id, "parcel")
    lu = db.latest(project_id, "landuse", scenario)
    fs = db.latest(project_id, "feasibility")
    law = db.latest(project_id, "law")
    if not any((pc, lu, fs, law)):
        raise InputError("보고서에 넣을 산출 결과가 없습니다. 토지조서·토지이용계획·사업타당성 중 하나를 먼저 실행하세요.")
    d = Deck(name, template)
    cw = d.w - 2 * M
    val = lambda r, k: r["metrics"][k]["value"]
    warnings = []
    if pc and lu and abs(val(pc, "parcel.area") - val(lu, "landuse.area")) > 1:
        warnings.append(f"토지조서 구역면적({val(pc, 'parcel.area'):,.1f}㎡)과 토지이용계획 구역면적"
                        f"({val(lu, 'landuse.area'):,.1f}㎡)이 다릅니다.")
    if lu and fs and fs["run"]["id"] < lu["run"]["id"]:
        warnings.append("토지이용계획이 사업타당성보다 나중에 갱신되었습니다. 사업타당성을 다시 실행하세요.")

    # 1. 총괄
    facts = []
    if lu:
        facts += [("구역면적", f"{val(lu, 'landuse.area'):,.0f}㎡"), ("계획 세대수", f"{val(lu, 'landuse.units'):,.0f}세대"),
                  ("계획인구", f"{val(lu, 'landuse.population'):,.0f}인"),
                  ("공원·녹지율", f"{val(lu, 'landuse.park_ratio'):.1f}%")]
    elif pc:
        facts += [("구역면적", f"{val(pc, 'parcel.area'):,.0f}㎡")]
    if pc:
        facts += [("편입 필지", f"{val(pc, 'parcel.count'):,.0f}필지")]
    if fs:
        i = val(fs, "fs.irr")
        facts += [("총사업비", _eok(val(fs, "fs.cost"))), ("NPV", _eok(val(fs, "fs.npv"))),
                  ("IRR", "산출 불가" if i is None else f"{i:.1f}%")]
    head = f"{name} 검토 결과 총괄"
    if fs:
        head = f"할인율 {val(fs, 'fs.rate'):.1f}% 기준 NPV {_eok(val(fs, 'fs.npv'))}, 수익성지수 {val(fs, 'fs.pi'):.2f}"
    s = d.slide("1. 총괄", head, " · ".join(dict.fromkeys(r["run"]["created_at"][:10] + " 산출" for r in (pc, lu, fs) if r)))
    per = 4
    bw = int(cw / per)
    for k, (a, b) in enumerate(facts):
        x, y = M + bw * (k % per), Cm(4.4) + Cm(3.1) * (k // per)
        _text(s, x, y, bw - Cm(0.4), Cm(0.6), a, 11, color=GRAY)
        _text(s, x, y + Cm(0.65), bw - Cm(0.4), Cm(1.2), b, 20, True, NAVY)
    y = Cm(4.4) + Cm(3.1) * ((len(facts) + per - 1) // per) + Cm(0.3)
    notes = [f"확인 필요: {w}" for w in warnings]
    if lu:
        ng = [c["항목"] for c in lu["tables"]["checks"] if c["판정"] == "부적합"]
        notes.append("법정 기준 부적합 항목: " + (", ".join(ng) if ng else "없음(조례 기준은 별도 확인)"))
    if law:
        notes.append("규모 기준 해당 절차: " + (law["metrics"]["law.required"]["text"] or "없음"))
    if pc and val(pc, "parcel.checks"):
        notes.append(f"토지조서 확인 필요 항목 {val(pc, 'parcel.checks'):,.0f}건")
    _text(s, M, y, cw, Cm(4), "\n".join(([narrative.strip(), ""] if narrative.strip() else []) + notes), 13)

    # 2. 토지현황
    if pc:
        jm = _top(pc["tables"]["jimok"], "jimok")
        t0 = pc["tables"]["jimok"][0]
        s = d.slide("2. 토지 현황", f"편입 {val(pc, 'parcel.count'):,.0f}필지 중 {_josa(t0['jimok'])} 면적의 {t0['비율']:.1%}로 가장 큼",
                    pc["metrics"]["parcel.count"]["source"] + " · 전부 편입은 공부면적, 일부 편입은 구적면적")
        cd = CategoryChartData()
        cd.categories = [r["jimok"] for r in reversed(jm)]
        cd.add_series("면적(㎡)", [round(r["면적"]) for r in reversed(jm)])
        ch = s.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, M, Cm(4.2), int(cw * 0.46), Cm(13.5), cd).chart
        _style_chart(ch, False)
        ch.has_title = False
        ch.value_axis.visible, ch.value_axis.has_major_gridlines = False, False
        ch.category_axis.format.line.color.rgb = LINE
        pl = ch.plots[0]
        pl.gap_width, pl.has_data_labels = 50, True
        pl.data_labels.number_format, pl.data_labels.number_format_is_linked = "#,##0", False
        pl.series[0].format.fill.solid()
        pl.series[0].format.fill.fore_color.rgb = NAVY
        tot = sum(r["면적"] for r in jm)
        x = M + int(cw * 0.5)
        _table(s, x, Cm(4.2), int(cw * 0.5), ["지목", "필지", "면적(㎡)", "구성비"],
               [[r["jimok"], f"{r['필지수']:,}", f"{r['면적']:,.0f}", f"{r['비율']:.1%}"] for r in jm]
               + [["합계", f"{sum(r['필지수'] for r in jm):,}", f"{tot:,.0f}", "100.0%"]], [3, 1.6, 3, 2], aligns=[LFT, R, R, R])
        z = pc["tables"]["zones"]
        if z:
            _table(s, x, Cm(4.2) + Cm(0.72 * (len(jm) + 3)), int(cw * 0.5), ["용도지역", "면적(㎡)", "구성비"],
                   [[r["용도지역"], f"{r['면적']:,.0f}", f"{r['비율']:.1%}"] for r in z[:6]], [4.6, 3, 2], aligns=[LFT, R, R])

    # 3. 토지이용계획
    if lu:
        rows, sm = lu["tables"]["rows"], lu["run"]["scenario"]
        s = d.slide("3. 토지이용계획", f"{sm}: {val(lu, 'landuse.units'):,.0f}세대 · {val(lu, 'landuse.population'):,.0f}인, "
                                   f"공원·녹지율 {val(lu, 'landuse.park_ratio'):.1f}%", "토지이용계획표")
        pages = rows[:17]
        body = [[r["name"], r.get("zone") or "-", f"{r['area']:,.0f}", f"{r['ratio']:.1%}",
                 f"{r['far']:g}%" if r.get("far") else "-", f"{r['units']:,}" if r["units"] else "-",
                 f"{r['population']:,.0f}" if r["units"] else "-"] for r in pages]
        if len(rows) > 17:
            warnings.append(f"토지이용계획 용지가 {len(rows)}개여서 PPT에는 17개만 표시했습니다.")
        body.append(["합계", "", f"{sum(r['area'] for r in rows):,.0f}", f"{sum(r['ratio'] for r in rows):.1%}", "",
                     f"{val(lu, 'landuse.units'):,.0f}", f"{val(lu, 'landuse.population'):,.0f}"])
        _table(s, M, Cm(4.2), cw, ["용지", "용도지역", "면적(㎡)", "구성비", "용적률", "세대수", "인구(인)"], body,
               [4, 4, 3, 2, 2, 2, 2.4], aligns=[LFT, LFT, R, R, R, R, R])
        names = db.scenarios(project_id)
        if len(names) > 1:
            data = [db.latest(project_id, "landuse", n) for n in names[:4]]
            keys = ["area", "units", "population", "density", "park", "park_ratio", "gfa"]
            body = []
            for k in keys:
                m0 = data[0]["metrics"][f"landuse.{k}"]
                dg = 1 if k in ("density", "park_ratio") else 0
                body.append([f"{m0['label']}({m0['unit']})", *[f"{x['metrics'][f'landuse.{k}']['value']:,.{dg}f}" for x in data]])
            body.append(["부적합 항목", *[", ".join(c["항목"] for c in x["tables"]["checks"] if c["판정"] == "부적합") or "없음"
                                    for x in data]])
            hi = max(data, key=lambda x: x["metrics"]["landuse.units"]["value"])
            s = d.slide("3. 토지이용계획", f"대안 비교: 세대수는 {_josa(hi['run']['scenario'])} "
                                       f"{hi['metrics']['landuse.units']['value']:,.0f}세대로 가장 많음", "대안별 토지이용계획표")
            _table(s, M, Cm(4.2), cw, ["지표", *names[:4]], body, [3.4] + [3] * len(data), 11, 1.0, [LFT] + [R] * len(data))

    # 4. 기준 검토 — 계획 기준과 이행절차를 나눠 싣는다
    def review(rows, key, headline):
        for i in range(0, len(rows), 11):
            s = d.slide("4. 법정 기준·절차 검토", headline + (" (계속)" if i else ""),
                        "각 항목 근거 법령 · 조례 기준과 최종 대상 여부는 관할기관 확인 필요")
            _table(s, M, Cm(4.2), cw, [key, "계획", "기준", "판정", "근거"],
                   [[c[k] for k in (key, "계획", "기준", "판정", "근거")] for c in rows[i:i + 11]],
                   [4.4, 3.2, 6.4, 2, 8], 10, 1.2, [LFT, R, LFT, C, LFT])
    if lu:
        rows = lu["tables"]["checks"]
        ng = [c["항목"] for c in rows if c["판정"] == "부적합"]
        review(rows, "항목", f"계획 기준 부적합 {len(ng)}건" + (f": {ng[0]}" + (" 등" if len(ng) > 1 else "") if ng else ""))
    if law:
        rows = law["tables"]["screening"]
        review(rows, "절차", f"규모 기준 이행 대상 절차 {sum(c['판정'] == '대상' for c in rows)}건")

    # 5. 사업성
    if fs:
        fl, sens = fs["tables"]["flow"], fs["tables"]["sensitivity"]
        s = d.slide("5. 사업타당성", f"총수입 {_eok(val(fs, 'fs.revenue'))}, 총비용 {_eok(val(fs, 'fs.cost'))}, "
                                 f"최대 소요자금 {_eok(val(fs, 'fs.peak'))}",
                    fs["metrics"]["fs.npv"]["source"] + " · 세전, VAT 제외, 금융비용 제외")
        _text(s, M, Cm(3.9), int(cw * 0.6), Cm(0.6), "연차별 현금흐름 (억원)", 12, True)
        cd = CategoryChartData()
        cd.categories = [str(f["year"]) for f in fl]
        for lab, k, sg in (("수입", "rev", 1), ("비용", "cost", -1)):
            cd.add_series(lab, [round(sg * f[k] / 100, 1) for f in fl])
        ch = s.shapes.add_chart(XL_CHART_TYPE.COLUMN_STACKED, M, Cm(4.6), int(cw * 0.6), Cm(12.8), cd).chart
        _style_chart(ch)
        ch.value_axis.major_gridlines.format.line.color.rgb = RGBColor(0xE3, 0xE7, 0xEB)
        ch.value_axis.format.line.fill.background()
        ch.value_axis.tick_labels.number_format, ch.value_axis.tick_labels.number_format_is_linked = "#,##0", False
        ch.category_axis.tick_label_position = XL_TICK_LABEL_POSITION.LOW
        ch.plots[0].gap_width, ch.plots[0].overlap = 60, 100
        for se, c in zip(ch.plots[0].series, (NAVY, ACCENT)):
            se.format.fill.solid()
            se.format.fill.fore_color.rgb = c
            se.invert_if_negative = False
        irr_v, pb = val(fs, "fs.irr"), val(fs, "fs.payback")
        body = [["NPV", _eok(val(fs, "fs.npv"))], ["IRR", "산출 불가" if irr_v is None else f"{irr_v:.2f}%"],
                ["수익성지수(PI)", f"{val(fs, 'fs.pi'):.3f}"], ["사업수지", _eok(val(fs, "fs.profit"))],
                ["투자금 회수", "기간 내 미회수" if pb is None else f"{pb:.0f}년"],
                ["손익분기 수입 변동률", f"{val(fs, 'fs.breakeven'):+.1f}%"]]
        if "fs.interest" in fs["metrics"]:
            body += [["총이자", _eok(val(fs, "fs.interest"))], ["이자 차감 후 수지", _eok(val(fs, "fs.profit_after"))]]
        _table(s, M + int(cw * 0.64), Cm(4.6), int(cw * 0.36), ["지표", "값"], body, [3, 2.4], 11, 0.95, [LFT, R])

        cols = [k for k in sens[0] if k != "비용 변동"]
        be = val(fs, "fs.breakeven")
        s = d.slide("5. 사업타당성", f"수입이 {abs(be):.1f}% {'감소하면' if be <= 0 else '증가해야'} NPV가 0",
                    fs["metrics"]["fs.npv"]["source"])
        _text(s, M, Cm(3.9), cw, Cm(0.6), "수입·비용 변동에 따른 NPV (억원)", 12, True)
        _table(s, M, Cm(4.7), cw, ["비용 ＼ 수입", *[c.replace("+0%", "0%") for c in cols]],
               [[f"{r['비용 변동']:+.0%}".replace("+0%", "0%"), *[f"{r[c] / 100:,.0f}" for c in cols]] for r in sens],
               [2.4] + [2] * len(cols), 11, 0.95, [C] + [R] * len(cols))
        dl = fs["tables"]["delay"]
        _text(s, M, Cm(13.0), cw, Cm(0.6), "수입 지연에 따른 변화", 12, True)
        _table(s, M, Cm(13.8), int(cw * 0.6), ["수입 지연", "NPV(억원)", "IRR"],
               [["지연 없음" if r["지연"] == 0 else f"{r['지연']}년", f"{r['npv'] / 100:,.0f}",
                 "산출 불가" if r["irr"] is None else f"{r['irr']:.2%}"] for r in dl], [2, 2, 2], 11, 0.85, [C, R, R])
    d.prs.save(str(path))
    return {"path": path, "slides": d.no, "warnings": warnings}


def collect_metrics(db: Database, project_id: int, scenario: str | None = None) -> list[dict]:
    out = []
    for prog, sc in (("law", None), ("parcel", None), ("landuse", scenario), ("feasibility", None)):
        r = db.latest(project_id, prog, sc)
        if r:
            out += r["metrics"].values()
    return out


def run(db: Database, project_id: int, name: str, out: Path, scenario: str | None = None, template=None,
        narrative: str = "") -> dict:
    res = build(db, project_id, name, out / "5_검토보고서.pptx", scenario, template, narrative)
    db.save_run(project_id, "report", {"scenario": scenario, "template": str(template or "")},
                metrics=[{"key": "report.slides", "label": "장표 수", "value": res["slides"], "unit": "장"}])
    return res
