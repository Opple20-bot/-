"""원본 → 쪽(또는 구역·문단 블록) 단위 텍스트. 원본은 읽기만 한다."""
from __future__ import annotations

from dataclasses import dataclass


class ExtractError(RuntimeError):
    pass


@dataclass
class Page:
    no: int
    locator: str   # 'p.12' 또는 '구역1 문단35~62'
    text: str
    method: str
    flag: str = ""  # 'OCR필요' | '글꼴깨짐의심' | ''


def blocks(paras: list[tuple[int, int, str]], method: str, size: int = 1500) -> list[Page]:
    """쪽 정보가 없는 HWP/HWPX를 문단 경계에서 끊어 블록으로 묶는다. 블록 번호는 쪽 번호가 아니다."""
    out, buf, n = [], [], 0

    def flush():
        if buf:
            sec, a, b = buf[0][0], buf[0][1], buf[-1][1]
            out.append(Page(len(out) + 1, f"구역{sec} 문단{a}~{b}", "\n".join(t for *_, t in buf), method))
            buf.clear()
    for sec, i, t in paras:
        if not t.strip():
            continue
        if buf and (sec != buf[0][0] or n + len(t) > size):
            flush()
            n = 0
        buf.append((sec, i, t))
        n += len(t)
    flush()
    return out


def extract(path, ext: str, ocr: bool = False) -> tuple[str, list[Page]]:
    """(위치표기 방식, 쪽 목록)"""
    if ext == "pdf":
        from .pdf import read
        return "쪽", read(path, ocr)
    if ext == "hwp":
        from .hwp import read
        return "구역·문단", blocks(read(path), "HWP5")
    if ext == "hwpx":
        from .hwpx import read
        return "구역·문단", blocks(read(path), "HWPX")
    raise ExtractError(f"텍스트 추출을 지원하지 않는 형식입니다: {ext}")


def run(con, store, doc_id=None, ocr=False, force=False, echo=print) -> dict:
    q = ("SELECT d.*, b.ext FROM document d JOIN blob b USING(sha256) WHERE b.ext IN ('pdf','hwp','hwpx')"
         + (" AND d.doc_id=?" if doc_id else "")
         + ("" if force or doc_id else " AND (d.extract_status='대기'" + (" OR d.ocr_needed>0" if ocr else "") + ")"))
    stat = {"완료": 0, "실패": 0}
    for d in con.execute(q, (doc_id,) if doc_id else ()).fetchall():
        try:
            kind, pages = extract(store.path(d["sha256"]), d["ext"], ocr)
        except Exception as e:  # 문서 하나의 손상이 전체 작업을 멈추지 않게 하되, 이유는 남긴다
            note = str(e) if isinstance(e, ExtractError) else f"{type(e).__name__}: {e}"
            con.execute("UPDATE document SET extract_status='실패', extract_note=? WHERE doc_id=?", (note, d["doc_id"]))
            stat["실패"] += 1
            echo(f"  ✗ [{d['doc_id']}] {d['orig_name']}: {note}")
            con.commit()
            continue
        # 재추출하면 쪽 번호가 가리키는 글이 바뀔 수 있으므로 이 문서에서 나온 도출결과도 다시 만들어야 한다
        con.execute("DELETE FROM finding WHERE doc_id=?", (d["doc_id"],))
        con.execute("DELETE FROM page WHERE doc_id=?", (d["doc_id"],))
        con.execute("DELETE FROM fetch_log WHERE status='AI완료' AND url LIKE ?", (f"doc:{d['sha256']}:%",))
        con.executemany("INSERT INTO page VALUES(?,?,?,?,?,?)",
                        [(d["doc_id"], p.no, p.locator, p.text, p.method, p.flag) for p in pages])
        need = sum(bool(p.flag) for p in pages)
        con.execute("UPDATE document SET extract_status='완료', extract_note=?, locator_kind=?, pages=?, ocr_needed=? WHERE doc_id=?",
                    (f"{need}쪽은 글자를 신뢰할 수 없음(스캔·글꼴)" if need else None, kind, len(pages), need, d["doc_id"]))
        con.commit()
        stat["완료"] += 1
        echo(f"  ✓ [{d['doc_id']}] {d['orig_name']}: {len(pages)}{'쪽' if kind == '쪽' else '블록'}"
             + (f", 확인 필요 {need}쪽" if need else ""))
    return stat
