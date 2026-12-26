"""인용 검증. 도출결과의 인용문이 추출한 원문에 글자 그대로 있는지 확인한다."""
from __future__ import annotations

import re
import unicodedata

_DROP = re.compile(r"[\s|]+")


def norm(s: str) -> str:
    return _DROP.sub("", unicodedata.normalize("NFC", s))


def locate(con, doc_id: int, quote: str, page_no: int | None) -> int | None:
    """인용문이 있는 쪽 번호. 적힌 쪽을 먼저 보고, 없으면 문서 전체에서 유일할 때만 고쳐 준다."""
    q = norm(quote)
    if len(q) < 6:
        return None
    pages = con.execute("SELECT page_no, text FROM page WHERE doc_id=? ORDER BY page_no", (doc_id,)).fetchall()
    texts = [(p[0], norm(p[1])) for p in pages]
    if any(n == page_no and q in t for n, t in texts):
        return page_no
    hits = [n for n, t in texts if q in t]
    if len(hits) == 1:
        return hits[0]
    if not hits:  # 쪽 경계에 걸친 문장
        for (n, a), (_, b) in zip(texts, texts[1:]):
            if q in a[-len(q):] + b[: len(q)]:
                return n
    return None


def numbers(s: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in re.findall(r"\d[\d,.]*", s)}
