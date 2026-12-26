"""공공데이터포털 '국토교통부_토지이음_고시목록' CSV 적재(이용허락범위 제한 없음)."""
from __future__ import annotations

import csv
import io
import re
from pathlib import Path

COLS = {"고시번호": "notice_no", "고시일": "notice_date", "고시명": "title", "접속링크주소": "url"}


def load(con, path: Path) -> int:
    raw = Path(path).read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = raw.decode("cp949", "replace")
    rd = csv.DictReader(io.StringIO(text, newline=""))
    head = {(h or "").replace(" ", ""): h for h in rd.fieldnames or []}
    missing = [c for c in COLS if c not in head]
    if missing:
        raise ValueError(f"고시목록 CSV가 아닙니다. 없는 열: {', '.join(missing)}")

    def rows():
        for r in rd:
            d = re.sub(r"\D", "", r[head["고시일"]] or "")
            yield (r[head["고시번호"]], f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) >= 8 else r[head["고시일"]],
                   r[head["고시명"]], r[head["접속링크주소"]])
    with con:  # 전체 교체가 도중에 실패하면 이전 목록을 유지
        con.execute("DELETE FROM gosi")
        con.executemany("INSERT INTO gosi VALUES(?,?,?,?)", rows())
    return con.execute("SELECT COUNT(*) FROM gosi").fetchone()[0]
