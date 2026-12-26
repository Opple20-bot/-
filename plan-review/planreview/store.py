"""원본 보존소. 받은 바이트를 그대로 SHA-256 이름으로 저장하고 절대 덮어쓰지 않는다."""
from __future__ import annotations

import hashlib
import io
import os
import stat
import zipfile
from pathlib import Path, PurePosixPath

from .db import now

MAX_MEMBER = 1 << 30  # zip 안 파일 하나의 한도(1GB)
EXTS = {"pdf", "hwp", "hwpx", "zip", "xlsx", "xls", "csv", "docx", "doc", "txt", "xml", "jpg", "png", "dwg", "dxf", "shp"}


class NotADocument(ValueError):
    """서버가 문서 대신 오류·안내 화면을 돌려준 경우."""


def sniff(data: bytes, name: str = "") -> str:
    ext = PurePosixPath(name.replace("\\", "/")).suffix.lower().lstrip(".")
    if data[:1024].lstrip()[:5] == b"%PDF-":
        return "pdf"
    if data[:4] == b"PK\x03\x04":
        try:
            names = zipfile.ZipFile(io.BytesIO(data)).namelist()
        except zipfile.BadZipFile:
            raise NotADocument("압축 파일이 손상되었습니다(내려받기 중단 가능성).")
        if "Contents/content.hpf" in names or any(n.startswith("Contents/section") for n in names):
            return "hwpx"
        return "docx" if "word/document.xml" in names else "xlsx" if "xl/workbook.xml" in names else "zip"
    if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        return "hwp" if ext not in ("xls", "doc", "ppt") else ext
    if data[:17] == b"HWP Document File":
        return "hwp"
    head = data[:2048].lstrip().lower()
    if head.startswith((b"<!doctype html", b"<html")) or b"<html" in head or b"<script" in head:
        raise NotADocument("문서가 아니라 웹 화면(HTML)이 내려왔습니다. 로그인·차단·만료된 주소인지 확인하세요.")
    if ext in EXTS - {"pdf", "hwp", "hwpx", "zip", "docx", "xlsx"}:
        return ext
    raise NotADocument(f"파일 내용이 확장자({ext or '없음'})와 맞지 않거나 지원하지 않는 형식입니다.")


class Store:
    def __init__(self, root: Path, con):
        self.root, self.con = root, con

    def path(self, sha: str) -> Path:
        return self.root / self.con.execute("SELECT path FROM blob WHERE sha256=?", (sha,)).fetchone()[0]

    def add(self, data: bytes, *, name: str, source_url: str, method: str, plan_id=None, page_url="", role="",
            http_status=None, last_modified="", parent_doc=None) -> tuple[int, bool]:
        """(doc_id, 새로 저장했는지). 같은 내용·같은 출처면 기존 기록을 돌려준다."""
        if not data:
            raise NotADocument("빈 파일입니다.")
        ext = sniff(data, name)
        sha = hashlib.sha256(data).hexdigest()
        rel = Path("originals") / sha[:2] / f"{sha}.{ext}"
        dst = self.root / rel
        if not dst.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            tmp = dst.with_suffix(".part")
            tmp.write_bytes(data)
            os.replace(tmp, dst)
            dst.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
        c = self.con
        c.execute("INSERT OR IGNORE INTO blob VALUES(?,?,?,?,?)", (sha, len(data), ext, rel.as_posix(), now()))
        old = c.execute("SELECT doc_id, plan_id FROM document WHERE sha256=? AND source_url=? AND orig_name=?",
                        (sha, source_url, name)).fetchone()
        if old:
            if plan_id and not old["plan_id"]:
                c.execute("UPDATE document SET plan_id=? WHERE doc_id=? OR parent_doc=?", (plan_id, old[0], old[0]))
            c.commit()
            return old[0], False
        doc = c.execute(
            "INSERT INTO document(plan_id,sha256,orig_name,role,source_url,page_url,retrieved_at,method,http_status,"
            "last_modified,parent_doc) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (plan_id, sha, name, role, source_url, page_url, now(), method, http_status, last_modified, parent_doc)).lastrowid
        c.commit()
        if ext == "zip":
            self._unzip(data, doc, source_url, page_url, plan_id)
        return doc, True

    def _unzip(self, data, parent, source_url, page_url, plan_id):
        z = zipfile.ZipFile(io.BytesIO(data))
        skipped = []
        for i in z.infolist():
            if i.is_dir():
                continue
            name = i.filename
            if not i.flag_bits & 0x800:  # UTF-8 표시가 없으면 국내 압축 프로그램의 CP949일 가능성이 높다
                try:
                    name = name.encode("cp437").decode("cp949")
                except (UnicodeEncodeError, UnicodeDecodeError):
                    pass
            if i.file_size > MAX_MEMBER or i.flag_bits & 1:
                skipped.append(f"{name}(암호 또는 용량 초과)")
                continue
            try:
                self.add(z.read(i), name=name, source_url=f"{source_url}#{name}", method="압축해제", plan_id=plan_id,
                         page_url=page_url, parent_doc=parent)
            except NotADocument:
                skipped.append(name)
        self.con.execute("UPDATE document SET extract_status='묶음', extract_note=? WHERE doc_id=?",
                         ("제외: " + ", ".join(skipped)[:900] if skipped else None, parent))
        self.con.commit()

    def verify(self) -> list[str]:
        """저장된 원본이 받은 그대로인지 해시로 확인한다."""
        bad = []
        for r in self.con.execute("SELECT * FROM blob"):
            p = self.root / r["path"]
            if not p.exists():
                bad.append(f"없음: {r['path']}")
            else:
                with open(p, "rb") as f:
                    if hashlib.file_digest(f, "sha256").hexdigest() != r["sha256"]:
                        bad.append(f"변조·손상: {r['path']}")
        return bad
