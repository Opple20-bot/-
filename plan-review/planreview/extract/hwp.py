"""HWP 5.0 본문 추출. 한글과컴퓨터가 공개한 'HWP 문서 파일 형식 5.0' 레코드 구조를 읽는다."""
from __future__ import annotations

import struct
import zlib

import olefile

from . import ExtractError

PARA_HEADER, PARA_TEXT, CTRL_HEADER, LIST_HEADER = 66, 67, 71, 72
_CHAR = {0, 10, 13, 24, 25, 26, 27, 28, 29, 30, 31}   # 2바이트. 나머지 제어문자는 16바이트를 차지한다


def _text(b: bytes) -> str:
    out, i, n = [], 0, len(b) // 2
    u = struct.unpack(f"<{n}H", b[: n * 2])
    start = 0

    def take(end):
        if end > start:
            out.append(b[start * 2: end * 2].decode("utf-16-le", "replace"))
    while i < n:
        c = u[i]
        if c >= 32:
            i += 1
            continue
        take(i)
        if c in _CHAR:
            out.append({10: "\n", 24: "-", 30: " ", 31: " "}.get(c, ""))
            i += 1
        else:
            if c == 9:
                out.append("\t")
            i += 8
        start = i
    take(n)
    return "".join(out)


def _records(data: bytes):
    pos = 0
    while pos + 4 <= len(data):
        h, = struct.unpack_from("<I", data, pos)
        pos += 4
        tag, level, size = h & 0x3FF, (h >> 10) & 0x3FF, h >> 20
        if size == 0xFFF:
            size, = struct.unpack_from("<I", data, pos)
            pos += 4
        if pos + size > len(data):
            raise ExtractError("본문 레코드가 잘렸습니다(손상된 HWP).")
        yield tag, level, data[pos: pos + size]
        pos += size


def _tree(data: bytes):
    root = (None, b"", [])
    stack = [(-1, root)]
    for tag, level, body in _records(data):
        node = (tag, body, [])
        while stack[-1][0] >= level:
            stack.pop()
        stack[-1][1][2].append(node)
        stack.append((level, node))
    return root


def _para(node) -> list[str]:
    """문단 레코드 하나 → 줄 목록. 표는 행마다 '셀 | 셀'."""
    out = []
    text = "".join(_text(b) for t, b, _ in node[2] if t == PARA_TEXT)
    if text.strip():
        out.append(text)
    for t, b, kids in node[2]:
        if t != CTRL_HEADER:
            continue
        cid = b[:4][::-1]
        if cid == b"tbl ":
            out += _table(kids)
        elif cid in (b"secd", b"cold"):
            continue
        else:
            out += _lists((t, b, kids))
    return out


def _lists(node) -> list[str]:
    """글상자·머리말·각주 등 컨트롤 안의 문단을 나온 순서대로."""
    out = []
    for k in node[2]:
        out += _para(k) if k[0] == PARA_HEADER else _lists(k)
    return out


def _table(kids) -> list[str]:
    rows: dict[int, list] = {}
    caption, cell = [], None
    for k in kids:
        tag, b, sub = k
        if tag == LIST_HEADER:
            cell = None
            # 셀 목록은 LIST_HEADER 8바이트 뒤에 열·행 주소가 이어진다. 표 캡션은 그보다 앞서 나오고 길이가 짧다.
            if len(b) >= 34:
                col, row = struct.unpack_from("<HH", b, 8)
                cell = [col, []]
                rows.setdefault(row, []).append(cell)
            for q in sub:
                if q[0] == PARA_HEADER:
                    (cell[1] if cell else caption).extend(_para(q))
        elif tag == PARA_HEADER:  # 문단이 LIST_HEADER와 같은 수준에 놓이는 파일
            (cell[1] if cell else caption).extend(_para(k))
    return caption + [" | ".join(" ".join(c[1]).replace("\n", " ").strip() for c in sorted(rows[r], key=lambda c: c[0]))
                      for r in sorted(rows)]


def read(path) -> list[tuple[int, int, str]]:
    with open(path, "rb") as f:
        if f.read(17) == b"HWP Document File":
            raise ExtractError("한글 97 이전 형식(HWP 3.0)입니다. 한글에서 HWPX 또는 PDF로 저장해 함께 등록하세요.")
    if not olefile.isOleFile(str(path)):
        raise ExtractError("HWP 5.0 파일이 아닙니다.")
    with olefile.OleFileIO(str(path)) as o:
        if not o.exists("FileHeader"):
            raise ExtractError("HWP 5.0 파일이 아닙니다(FileHeader 없음).")
        head = o.openstream("FileHeader").read()
        flags, = struct.unpack_from("<I", head, 36)
        if flags & 2:
            raise ExtractError("암호가 걸린 HWP입니다. 한글에서 암호를 풀어 저장한 뒤 다시 등록하세요.")
        if flags & 4:
            raise ExtractError("배포용(복사 제한) HWP입니다. 한글에서 PDF로 인쇄·저장해 함께 등록하세요.")
        secs = sorted((e for e in o.listdir() if e[0] == "BodyText"), key=lambda e: int(e[1].removeprefix("Section")))
        if not secs:
            raise ExtractError("HWP 본문이 없습니다.")
        out = []
        for s, e in enumerate(secs, 1):
            data = o.openstream(e).read()
            if flags & 1:
                data = zlib.decompressobj(-15).decompress(data)
            for i, p in enumerate((k for k in _tree(data)[2] if k[0] == PARA_HEADER), 1):
                out.append((s, i, "\n".join(_para(p))))
    return out
