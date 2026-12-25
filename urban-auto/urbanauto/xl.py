"""엑셀 공통 서식. 입력=파란 글자+연노랑, 수식=검정 글자로 통일한다."""
from __future__ import annotations

from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

FONT = "맑은 고딕"
_thin = Side(style="thin", color="BFC5CC")
BORDER = Border(left=_thin, right=_thin, top=_thin, bottom=_thin)
HEAD = PatternFill("solid", fgColor="1F3A5F")
INPUT = PatternFill("solid", fgColor="FFF9E0")
TOTAL = PatternFill("solid", fgColor="E8EDF3")
STATUS = {"부적합": "F8D7DA", "대상": "FDE8C8", "근접": "FFF3CD", "원문확인": "FFF3CD", "검토필요": "FFF3CD",
          "적합": "DDF0E0", "변경": "FDE8C8", "신설": "DDF0E0", "삭제": "F8D7DA"}

def title(ws, text: str, sub: str = "") -> int:
    ws["A1"] = text
    ws["A1"].font = Font(name=FONT, size=14, bold=True, color="1F3A5F")
    if sub:
        ws["A2"] = sub
        ws["A2"].font = Font(name=FONT, size=9, color="5B6570")
    ws.sheet_view.showGridLines = False
    return 4


def header(ws, row: int, names: list[str]) -> None:
    for i, n in enumerate(names, 1):
        c = ws.cell(row, i, n)
        c.font = Font(name=FONT, size=10, bold=True, color="FFFFFF")
        c.fill, c.border = HEAD, BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def put(ws, row: int, col: int, value, fmt: str | None = None, kind: str = "calc", wrap: bool = False):
    c = ws.cell(row, col, value)
    if kind != "formula" and isinstance(value, str) and value.startswith("="):
        c.data_type = "s"          # 지번·의견란 등 외부 문자열이 수식으로 실행되지 않게 막는다
    c.font = Font(name=FONT, size=10, color="0000FF" if kind == "input" else "000000", bold=kind == "total")
    c.border = BORDER
    if kind == "input":
        c.fill = INPUT
    if kind == "total":
        c.fill = TOTAL
    if fmt:
        c.number_format = fmt
    c.alignment = Alignment(vertical="center" if not wrap else "top", wrap_text=wrap)
    if isinstance(value, str) and value in STATUS:
        c.fill = PatternFill("solid", fgColor=STATUS[value])
        c.alignment = Alignment(horizontal="center", vertical="center")
    return c


def widths(ws, values: list[float]) -> None:
    for i, w in enumerate(values, 1):
        ws.column_dimensions[get_column_letter(i)].width = w


def page(ws, landscape: bool = True, repeat_row: int | None = None) -> None:
    ws.page_setup.orientation = "landscape" if landscape else "portrait"
    ws.page_setup.paperSize = 9
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    if repeat_row:
        ws.print_title_rows = f"{repeat_row}:{repeat_row}"
        ws.freeze_panes = f"A{repeat_row + 1}"
