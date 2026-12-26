from __future__ import annotations

import re
import zipfile

from lxml import etree

from . import ExtractError

_SKIP = {"secPr", "linesegarray"}


def _ln(e):
    return etree.QName(e).localname if isinstance(e.tag, str) else ""


def _t(e) -> str:
    out = [e.text or ""]
    for c in e:
        n = _ln(c)
        out.append({"lineBreak": "\n", "tab": "\t", "nbSpace": " ", "fwSpace": " "}.get(n, ""))
        # 변경추적에서 지운 글은 본문이 아니다. 표시 요소 자체에는 글이 없고 tail에 본문이 이어진다.
        out.append(c.tail or "")
    return "".join(out)


def _para(p) -> list[str]:
    """문단 하나를 줄 목록으로. 표는 행마다 '셀 | 셀' 한 줄."""
    line, out = [], []
    for run in p:
        if _ln(run) != "run":
            continue
        for x in run:
            n = _ln(x)
            if n == "t":
                line.append(_t(x))
            elif n == "tbl":
                if "".join(line).strip():
                    out.append("".join(line))
                    line = []
                out += _table(x)
            elif n == "equation":
                line += [s.text or "" for s in x if _ln(s) == "script"]
            elif n in _SKIP:
                continue
            else:  # 글상자·머리말·각주 등 안쪽 문단
                inner = [l for sub in _sublists(x) for q in sub if _ln(q) == "p" for l in _para(q)]
                if inner:
                    if "".join(line).strip():
                        out.append("".join(line))
                        line = []
                    out += inner
    if "".join(line).strip() or not out:
        out.append("".join(line))
    return out


def _sublists(x):
    """가장 바깥 subList만(중첩은 _para가 처리)."""
    for c in x:
        if _ln(c) == "subList":
            yield c
        elif _ln(c) not in ("p",):
            yield from _sublists(c)


def _table(t) -> list[str]:
    rows = []
    for tr in t:
        if _ln(tr) == "caption":
            rows += [l for x in _sublists(tr) for q in x if _ln(q) == "p" for l in _para(q)]
        elif _ln(tr) == "tr":
            cells = []
            for tc in tr:
                if _ln(tc) == "tc":
                    cells.append(" ".join(l for s in _sublists(tc) for q in s if _ln(q) == "p" for l in _para(q)).strip())
            rows.append(" | ".join(cells))
    return rows


def read(path) -> list[tuple[int, int, str]]:
    try:
        z = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        raise ExtractError("손상된 HWPX입니다.")
    with z:
        if "META-INF/manifest.xml" in z.namelist() and b"encryption-data" in z.read("META-INF/manifest.xml"):
            raise ExtractError("암호가 걸린 HWPX입니다. 한글에서 암호를 풀어 저장한 뒤 다시 등록하세요.")
        names = sorted((n for n in z.namelist() if re.fullmatch(r"Contents/section\d+\.xml", n)),
                       key=lambda n: int(re.search(r"\d+", n)[0]))
        if not names:
            raise ExtractError("HWPX 본문(section)이 없습니다.")
        out = []
        parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
        for s, n in enumerate(names, 1):
            root = etree.fromstring(z.read(n), parser)
            i = 0
            for p in root:
                if _ln(p) == "p":
                    i += 1
                    out.append((s, i, "\n".join(_para(p))))
    return out
