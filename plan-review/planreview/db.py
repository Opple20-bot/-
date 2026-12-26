"""SQLite 저장소. 계획(plan)·원본(document)·쪽 텍스트(page)·도출결과(finding)를 분리해 관리한다."""
from __future__ import annotations

import csv
import sqlite3
from datetime import datetime
from pathlib import Path

DATA = Path(__file__).parent / "data"

SCHEMA = """
CREATE TABLE IF NOT EXISTS plan_type(
  type_id TEXT PRIMARY KEY, name TEXT NOT NULL, level TEXT, category TEXT, scope TEXT, statutory TEXT,
  law TEXT, article TEXT, effective TEXT, horizon_years TEXT, review_years TEXT, authority TEXT,
  priority TEXT, match TEXT, source_ids TEXT, note TEXT);
CREATE TABLE IF NOT EXISTS relation(
  rel_id TEXT PRIMARY KEY, lower_type TEXT REFERENCES plan_type, upper_type TEXT REFERENCES plan_type,
  kind TEXT, law TEXT, article TEXT, effective TEXT, condition TEXT, summary TEXT);
CREATE TABLE IF NOT EXISTS source(
  source_id TEXT PRIMARY KEY, name TEXT, org TEXT, url TEXT, covers TEXT, collect_class TEXT, route TEXT,
  auth TEXT, formats TEXT, license TEXT, verified TEXT, checked_on TEXT, caution TEXT);

CREATE TABLE IF NOT EXISTS plan(
  plan_id INTEGER PRIMARY KEY, type_id TEXT REFERENCES plan_type, title TEXT NOT NULL,
  authority TEXT,                       -- 수립기관
  established_on TEXT,                  -- 승인·고시·공고일 (YYYY 또는 YYYY-MM-DD)
  notice_no TEXT,                       -- 고시·공고 번호
  start_year INTEGER, target_year INTEGER,   -- 계획기간
  status TEXT NOT NULL DEFAULT '미확인' CHECK(status IN ('확정','안','수립중','폐지','미확인')),
  status_basis TEXT,                    -- 상태 판단 근거
  source_id TEXT REFERENCES source, page_url TEXT NOT NULL DEFAULT '', posted_on TEXT,
  checked_on TEXT, note TEXT,
  UNIQUE(title, page_url));
CREATE TABLE IF NOT EXISTS plan_region(
  plan_id INTEGER REFERENCES plan ON DELETE CASCADE, sido TEXT NOT NULL DEFAULT '', unit TEXT NOT NULL DEFAULT '',
  confidence TEXT NOT NULL DEFAULT '확인', PRIMARY KEY(plan_id, sido, unit));

CREATE TABLE IF NOT EXISTS blob(
  sha256 TEXT PRIMARY KEY, size INTEGER NOT NULL, ext TEXT, path TEXT NOT NULL, stored_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS document(
  doc_id INTEGER PRIMARY KEY, plan_id INTEGER REFERENCES plan, sha256 TEXT NOT NULL REFERENCES blob,
  orig_name TEXT, role TEXT, source_url TEXT NOT NULL, page_url TEXT, retrieved_at TEXT NOT NULL,
  method TEXT NOT NULL, http_status INTEGER, last_modified TEXT, parent_doc INTEGER REFERENCES document,
  extract_status TEXT NOT NULL DEFAULT '대기', extract_note TEXT, locator_kind TEXT, pages INTEGER, ocr_needed INTEGER,
  UNIQUE(sha256, source_url, orig_name));
CREATE TABLE IF NOT EXISTS page(
  doc_id INTEGER REFERENCES document ON DELETE CASCADE, page_no INTEGER, locator TEXT, text TEXT, method TEXT,
  flag TEXT, PRIMARY KEY(doc_id, page_no));

CREATE TABLE IF NOT EXISTS finding(
  finding_id INTEGER PRIMARY KEY AUTOINCREMENT,  -- 번호를 재사용하지 않아야 검토의견의 근거가 다른 문장으로 바뀌지 않는다
  doc_id INTEGER REFERENCES document, page_no INTEGER, category TEXT NOT NULL,
  label TEXT, value REAL, unit TEXT, year INTEGER, statement TEXT, quote TEXT NOT NULL,
  context TEXT NOT NULL DEFAULT '',  -- 비어 있지 않으면 종전·타 계획을 설명하는 구간의 문장. 상충 비교에서 뺀다
  verified INTEGER NOT NULL, method TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS review_item(
  item_id INTEGER PRIMARY KEY, project_id INTEGER, kind TEXT NOT NULL, topic TEXT, grade TEXT, statement TEXT NOT NULL,
  basis TEXT, finding_ids TEXT, method TEXT NOT NULL, decision TEXT NOT NULL DEFAULT '검토 전', created_at TEXT NOT NULL);

CREATE TABLE IF NOT EXISTS project(
  project_id INTEGER PRIMARY KEY, name TEXT UNIQUE NOT NULL, site TEXT NOT NULL, sido TEXT, unit TEXT,
  keywords TEXT, as_of TEXT, created_at TEXT);
CREATE TABLE IF NOT EXISTS project_plan(
  project_id INTEGER REFERENCES project ON DELETE CASCADE, plan_id INTEGER REFERENCES plan, slot TEXT, currency TEXT,
  PRIMARY KEY(project_id, plan_id));

CREATE TABLE IF NOT EXISTS gosi(notice_no TEXT, notice_date TEXT, title TEXT, url TEXT);
CREATE INDEX IF NOT EXISTS ix_gosi ON gosi(notice_date);
CREATE TABLE IF NOT EXISTS fetch_log(at TEXT, url TEXT, status TEXT, detail TEXT);
"""


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read_csv(name: str) -> list[dict]:
    with open(DATA / name, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def connect(path: Path) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys=ON")
    con.executescript(SCHEMA)
    # 기준표는 배포 CSV가 원본이므로 매번 맞춘다. 사용자 자료(plan 이하)는 건드리지 않는다.
    for table, name in (("plan_type", "plan_types.csv"), ("source", "sources.csv"), ("relation", "relations.csv")):
        rows = read_csv(name)
        cols = list(rows[0])
        key = cols[0]
        con.executemany(
            f"INSERT INTO {table}({','.join(cols)}) VALUES({','.join(':' + c for c in cols)}) "
            f"ON CONFLICT({key}) DO UPDATE SET {','.join(f'{c}=excluded.{c}' for c in cols[1:])}", rows)
    con.execute("DELETE FROM relation WHERE rel_id NOT IN (%s)" % ",".join("?" * len(rows)), [r["rel_id"] for r in rows])
    con.commit()
    return con


def upsert_plan(con, title: str, *, page_url: str = "", regions=(), **f) -> int:
    """제목+게시쪽 URL이 같으면 같은 계획. 새로 받은 값이 있을 때만 갱신한다."""
    title = " ".join(title.split())
    row = con.execute("SELECT plan_id FROM plan WHERE title=? AND page_url=?", (title, page_url)).fetchone()
    f = {k: v for k, v in f.items() if v not in (None, "")}
    f["checked_on"] = now()[:10]
    if row:
        pid = row[0]
        con.execute(f"UPDATE plan SET {','.join(k + '=?' for k in f)} WHERE plan_id=?", [*f.values(), pid])
    else:
        f |= {"title": title, "page_url": page_url}
        pid = con.execute(f"INSERT INTO plan({','.join(f)}) VALUES({','.join('?' * len(f))})", list(f.values())).lastrowid
    for sido, unit, conf in regions:
        con.execute("INSERT INTO plan_region VALUES(?,?,?,?) ON CONFLICT DO UPDATE SET confidence=excluded.confidence",
                    (pid, sido, unit, conf))
    con.commit()
    return pid


def log(con, url: str, status: str, detail: str = "") -> None:
    con.execute("INSERT INTO fetch_log VALUES(?,?,?,?)", (now(), url, status, detail[:500]))
    con.commit()
