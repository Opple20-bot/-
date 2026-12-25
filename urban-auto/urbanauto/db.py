"""SQLite 저장소. 모든 산출값은 run(실행 이력)에 매달아 '어떤 입력으로 언제 나온 값인지' 추적한다."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

from .errors import InputError

SCHEMA_VERSION = 1

SCHEMA = """
CREATE TABLE project (
  id          INTEGER PRIMARY KEY,
  name        TEXT NOT NULL UNIQUE,
  kind        TEXT NOT NULL,               -- 도시개발 / 정비 / 산업단지 / 기타
  scenario    TEXT,                        -- 채택 대안. 화면·요청문·보고서가 모두 이 값을 따른다
  created_at  TEXT NOT NULL
);
CREATE TABLE run (
  id          INTEGER PRIMARY KEY,
  project_id  INTEGER NOT NULL REFERENCES project(id) ON DELETE CASCADE,
  program     TEXT NOT NULL,               -- law / parcel / landuse / feasibility / report
  scenario    TEXT NOT NULL DEFAULT '기본',
  params      TEXT NOT NULL,               -- 실행 조건(JSON)
  input_hash  TEXT NOT NULL,               -- 입력 파일 SHA-256
  status      TEXT NOT NULL CHECK (status IN ('ok','error')),
  message     TEXT NOT NULL DEFAULT '',
  created_at  TEXT NOT NULL
);
CREATE INDEX ix_run ON run(project_id, program, scenario, id);

-- 보고서가 읽는 유일한 수치 창구
CREATE TABLE metric (
  run_id  INTEGER NOT NULL REFERENCES run(id) ON DELETE CASCADE,
  key     TEXT NOT NULL,
  label   TEXT NOT NULL,
  value   REAL,
  text    TEXT,
  unit    TEXT NOT NULL DEFAULT '',
  source  TEXT NOT NULL DEFAULT '',
  PRIMARY KEY (run_id, key)
);
-- 표 형태 결과(JSON 행)
CREATE TABLE result_table (
  run_id  INTEGER NOT NULL REFERENCES run(id) ON DELETE CASCADE,
  name    TEXT NOT NULL,
  rows    TEXT NOT NULL,
  PRIMARY KEY (run_id, name)
);
CREATE TABLE parcel (
  run_id        INTEGER NOT NULL REFERENCES run(id) ON DELETE CASCADE,
  pnu           TEXT NOT NULL,
  jibun         TEXT, jimok TEXT, owner_type TEXT,
  official_area REAL, gis_area REAL NOT NULL, in_area REAL NOT NULL,
  ratio         REAL NOT NULL, status TEXT NOT NULL,
  price         REAL,
  PRIMARY KEY (run_id, pnu)
);
CREATE TABLE law (
  id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, law_id TEXT, watch INTEGER NOT NULL DEFAULT 1
);
CREATE TABLE law_version (
  id INTEGER PRIMARY KEY,
  law_ref INTEGER NOT NULL REFERENCES law(id) ON DELETE CASCADE,
  mst TEXT NOT NULL, promulgated TEXT, effective TEXT NOT NULL, fetched_at TEXT NOT NULL,
  UNIQUE (law_ref, mst, effective)
);
CREATE TABLE law_article (
  version_id INTEGER NOT NULL REFERENCES law_version(id) ON DELETE CASCADE,
  article TEXT NOT NULL,                   -- '제85조', '제10조의2'
  title TEXT NOT NULL, body TEXT NOT NULL,
  PRIMARY KEY (version_id, article)
);
"""


def now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def file_hash(*paths) -> str:
    h = hashlib.sha256()
    for p in paths:
        if p and Path(p).is_file():
            h.update(Path(p).read_bytes())
    return h.hexdigest()


class Database:
    def __init__(self, path: str | Path):
        self.path = str(path)
        with self.connect() as con:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                con.executescript(SCHEMA)
                con.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            elif version != SCHEMA_VERSION:
                raise InputError(f"DB 버전({version})이 프로그램({SCHEMA_VERSION})과 다릅니다. DB를 백업한 뒤 이관하세요.")

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        con.execute("PRAGMA foreign_keys = ON")
        try:
            yield con
            con.commit()
        except BaseException:
            con.rollback()
            raise
        finally:
            con.close()

    # ── 프로젝트 ─────────────────────────────
    def ensure_project(self, name: str, kind: str = "기타", scenario: str | None = None) -> int:
        if not name.strip():
            raise InputError("프로젝트 이름이 비어 있습니다.")
        with self.connect() as con:
            con.execute("INSERT INTO project(name, kind, scenario, created_at) VALUES (?,?,?,?)"
                        " ON CONFLICT(name) DO UPDATE SET kind=excluded.kind, scenario=excluded.scenario",
                        (name, kind, scenario, now()))
            return con.execute("SELECT id FROM project WHERE name=?", (name,)).fetchone()["id"]

    def projects(self) -> list[dict]:
        with self.connect() as con:
            return [dict(r) for r in con.execute("SELECT * FROM project ORDER BY id DESC")]

    # ── 실행 이력 ─────────────────────────────
    def save_run(self, project_id: int, program: str, params: dict, input_hash: str = "", scenario: str = "기본",
                 metrics: list[dict] = (), tables: dict[str, list[dict]] | None = None,
                 parcels: list[dict] = ()) -> int:
        """성공한 실행을 한 트랜잭션으로 저장한다. 중간에 실패하면 아무것도 남지 않는다."""
        with self.connect() as con:
            run_id = con.execute(
                "INSERT INTO run(project_id, program, scenario, params, input_hash, status, created_at)"
                " VALUES (?,?,?,?,?,'ok',?)",
                (project_id, program, scenario, json.dumps(params, ensure_ascii=False, default=str), input_hash, now()),
            ).lastrowid
            con.executemany(
                "INSERT INTO metric VALUES (?,?,?,?,?,?,?)",
                [(run_id, m["key"], m["label"], m.get("value"), m.get("text"), m.get("unit", ""), m.get("source", ""))
                 for m in metrics])
            con.executemany(
                "INSERT INTO result_table VALUES (?,?,?)",
                [(run_id, k, json.dumps(v, ensure_ascii=False, default=str)) for k, v in (tables or {}).items()])
            con.executemany(
                "INSERT INTO parcel VALUES (:run_id,:pnu,:jibun,:jimok,:owner_type,:official_area,:gis_area,:in_area,"
                ":ratio,:status,:price)", [{**p, "run_id": run_id} for p in parcels])
            return run_id

    def save_error(self, project_id: int, program: str, params: dict, message: str) -> None:
        with self.connect() as con:
            con.execute(
                "INSERT INTO run(project_id, program, params, input_hash, status, message, created_at)"
                " VALUES (?,?,?,'','error',?,?)",
                (project_id, program, json.dumps(params, ensure_ascii=False, default=str), message[:1000], now()))

    def runs(self, project_id: int, limit: int = 50) -> list[dict]:
        with self.connect() as con:
            return [dict(r) for r in con.execute(
                "SELECT id, program, scenario, status, message, created_at, substr(input_hash,1,10) AS input_hash"
                " FROM run WHERE project_id=? ORDER BY id DESC LIMIT ?", (project_id, limit))]

    def latest(self, project_id: int, program: str, scenario: str | None = None) -> dict | None:
        """가장 최근 성공 실행의 지표와 표."""
        sql = "SELECT * FROM run WHERE project_id=? AND program=? AND status='ok'"
        args: list = [project_id, program]
        if scenario:
            sql += " AND scenario=?"
            args.append(scenario)
        with self.connect() as con:
            run = con.execute(sql + " ORDER BY id DESC LIMIT 1", args).fetchone()
            if run is None:
                return None
            metrics = {r["key"]: dict(r) for r in con.execute("SELECT * FROM metric WHERE run_id=?", (run["id"],))}
            tables = {r["name"]: json.loads(r["rows"])
                      for r in con.execute("SELECT * FROM result_table WHERE run_id=?", (run["id"],))}
        return {"run": dict(run), "metrics": metrics, "tables": tables}

    def scenarios(self, project_id: int) -> list[str]:
        """가장 최근에 함께 산출한 토지이용 대안 목록. 설정 파일에서 지운 옛 대안은 나오지 않는다."""
        r = self.latest(project_id, "landuse")
        return json.loads(r["run"]["params"])["scenarios"] if r else []
