"""토지이음 자료실 '도시·군기본계획' 목록·첨부 수집.

목록과 상세쪽 첨부 구조(DownloadBig.jsp)는 2026-12-26 실제 화면으로 확인했다. 첨부를 인식하지 못하면
추측하지 않고 사람이 내려받을 주소를 알려준다."""
from __future__ import annotations

import re
from urllib.parse import parse_qs, urlencode, urljoin, urlsplit

from bs4 import BeautifulSoup

from .. import catalog
from ..db import log
from ..store import NotADocument
from .http import FetchError, filename

BASE = "https://www.eum.go.kr/web/in/pd/"
FILE_RE = re.compile(r"\.(pdf|hwpx?|zip)\b", re.I)


def _soup(content: bytes) -> BeautifulSoup:
    return BeautifulSoup(content.decode("cp949", "replace"), "lxml")


def parse_list(content: bytes) -> tuple[list[dict], int]:
    s = _soup(content)
    rows = []
    for tr in s.select("table tbody tr"):
        a = tr.find("a", href=re.compile(r"pdBoardDet\.jsp"))
        if not a:
            continue
        q = parse_qs(urlsplit(a["href"]).query)
        tds = [td.get_text(" ", strip=True) for td in tr.find_all("td")]
        rows.append({"title": a.get_text(" ", strip=True), "seq": q["seq"][0], "posted_on": tds[-1],
                     "attached": bool(tr.find("img", alt="첨부")),
                     "url": BASE + "pdBoardDet.jsp?" + urlencode({"bd_type": q["bd_type"][0], "seq": q["seq"][0], "gbn": "I", "subType": "C"})})
    pages = [int(m) for m in re.findall(r"pdBoardList\.jsp\?listSize=\d+&(?:amp;)?pageNo=(\d+)", str(s))]
    return rows, max(pages, default=1)


def parse_attachments(content: bytes, page_url: str) -> tuple[list[tuple[str, str]], list[str]]:
    """(바로 받을 수 있는 (이름, URL), 스크립트라서 사람이 눌러야 하는 이름)"""
    direct, manual = [], []
    for a in _soup(content).find_all("a"):
        text = a.get_text(" ", strip=True) or a.get("title", "")
        href, onclick = a.get("href") or "", a.get("onclick") or ""
        looks = FILE_RE.search(text) or FILE_RE.search(href) or re.search(r"file_?down|download", href, re.I)
        if not looks:
            continue
        if href and not href.startswith(("#", "javascript:")):
            # 접속마다 바뀌는 세션번호를 빼야 같은 파일의 출처가 항상 같은 주소로 남는다
            u = re.sub(r";jsessionid=[^?#]*", "", urljoin(page_url, href))
            if urlsplit(u).hostname and urlsplit(u).hostname.endswith("eum.go.kr") and (text, u) not in direct:
                direct.append((text, u))
        elif onclick or href.startswith("javascript:"):
            manual.append(text)
    return direct, manual


def sync_index(con, client, max_pages=None, echo=print) -> int:
    """목록만 받아 계획 대장에 올린다(파일은 받지 않음)."""
    n, page, last = 0, 1, 1
    while page <= min(last, max_pages or last):
        url = f"{BASE}pdBoardList.jsp?listSize=10&pageNo={page}&subType=C"
        rows, total = parse_list(client.get(url).content)
        last = max(last, total)
        if not rows:
            log(con, url, "이상", "목록을 읽지 못함")
            raise FetchError(f"토지이음 목록 {page}쪽에서 게시글을 찾지 못했습니다. 화면 구조가 바뀌었을 수 있습니다.")
        for r in rows:
            catalog.register(con, r["title"], source_id="S04", page_url=r["url"], posted_on=r["posted_on"], default_type="L01",
                             note="" if r["attached"] else "토지이음에 첨부 없음")
            n += 1
        log(con, url, "완료", f"{len(rows)}건")
        echo(f"  토지이음 목록 {page}/{last}쪽: {len(rows)}건")
        page += 1
    return n


def fetch_plan(con, store, client, plan, echo=print) -> int:
    """계획 하나의 첨부 원본을 받는다. 받은 문서 수를 돌려준다."""
    direct, manual = parse_attachments(client.get(plan["page_url"]).content, plan["page_url"])
    got = 0
    for text, url in direct:
        r = client.get(url)
        name = filename(r)
        if not FILE_RE.search(name) and FILE_RE.search(text):
            name = text
        try:
            store.add(r.content, name=name, source_url=url, method="자동(토지이음)", plan_id=plan["plan_id"],
                      page_url=plan["page_url"], http_status=r.status_code, last_modified=r.headers.get("Last-Modified", ""))
            got += 1
            echo(f"  ✓ {name}")
        except NotADocument as e:
            log(con, url, "실패", str(e))
            echo(f"  ✗ {text}: {e}")
    if manual or not direct:
        log(con, plan["page_url"], "수동 필요", "; ".join(manual))
        echo(f"  ! 자동으로 받지 못한 첨부가 있습니다{'(' + ', '.join(manual) + ')' if manual else ''}. "
             f"브라우저에서 받아 등록하세요: {plan['page_url']}")
    return got
