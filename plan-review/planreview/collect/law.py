"""법제처 국가법령정보 공동활용 API(행정규칙·자치법규). 인증값(OC)은 환경변수 LAW_OC로만 받는다."""
from __future__ import annotations

import os
from urllib.parse import urlencode, urljoin

from lxml import etree

from .. import catalog
from ..db import log
from ..store import NotADocument
from .http import FetchError, filename

ROOT = "https://www.law.go.kr/"


def _xml(client, path: str, **q):
    oc = os.environ.get("LAW_OC")
    if not oc:
        raise FetchError("법제처 인증값이 없습니다. open.law.go.kr에서 신청한 뒤 환경변수 LAW_OC에 넣으세요.")
    r = client.get(f"{ROOT}DRF/{path}?" + urlencode({"OC": oc, "type": "XML", **q}), robots=False)  # 공개 API
    try:
        x = etree.fromstring(r.content, etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True))
    except etree.XMLSyntaxError:
        raise FetchError("법제처가 XML 대신 안내 화면을 돌려주었습니다. 인증값과 등록된 IP·도메인을 확인하세요.")
    if "인증" in "".join(x.itertext())[:300] and x.find(".//totalCnt") is None and path.startswith("lawSearch"):
        raise FetchError("법제처 인증 실패: " + " ".join("".join(x.itertext()).split())[:150])
    return x, r.content


def _get(e, name: str) -> str:
    v = e.find(f".//{name}")
    return " ".join((v.text or "").split()) if v is not None else ""


def search(client, query: str, target="admrul", pages: int = 1) -> list[dict]:
    out = []
    for n in range(1, pages + 1):
        x, _ = _xml(client, "lawSearch.do", target=target, query=query, display=100, page=n)
        items = x.findall(f".//{'admrul' if target == 'admrul' else 'law'}")
        if target == "admrul":
            out += [{"id": _get(i, "행정규칙일련번호"), "title": _get(i, "행정규칙명"), "kind": _get(i, "행정규칙종류"),
                     "date": _get(i, "발령일자"), "no": _get(i, "발령번호"), "org": _get(i, "소관부처명"),
                     "state": _get(i, "현행연혁구분")} for i in items]
        else:
            out += [{"id": _get(i, "자치법규일련번호"), "title": _get(i, "자치법규명"), "kind": _get(i, "자치법규종류"),
                     "date": _get(i, "공포일자"), "no": _get(i, "공포번호"), "org": _get(i, "지자체기관명"), "state": ""} for i in items]
        if len(items) < 100:
            break
    return [o for o in out if o["id"]]


def fetch_admrul(con, store, client, item: dict, echo=print) -> int:
    """행정규칙 본문(XML 원본)과 첨부파일을 보존한다."""
    x, raw = _xml(client, "lawService.do", target="admrul", ID=item["id"])
    page = f"{ROOT}admRulLsInfoP.do?admRulSeq={item['id']}"
    d = item["date"]
    pid = catalog.register(con, item["title"], source_id="S03", page_url=page, authority=item["org"], notice_no=item["no"],
                           established_on=f"{d[:4]}-{d[4:6]}-{d[6:8]}" if len(d) == 8 else "",
                           status="확정" if item["state"] == "현행" else "미확인", status_basis="법제처 행정규칙 " + item["state"])
    meta = dict(method="자동(법제처 API)", plan_id=pid, page_url=page)
    # 인증값이 출처 기록에 남지 않도록 공개 주소를 적는다
    store.add(raw, name=f"{item['title']}.xml", source_url=f"{ROOT}DRF/lawService.do?target=admrul&ID={item['id']}&type=XML", role="본문", **meta)
    n = 1
    for link in dict.fromkeys(e.text.strip() for e in x.iter("첨부파일링크", "별표서식파일링크", "별표서식PDF파일링크") if e.text and e.text.strip()):
        url = urljoin(ROOT, link)
        try:
            r = client.get(url, robots=False)
            store.add(r.content, name=filename(r), source_url=url, role="첨부", http_status=200, **meta)
            n += 1
        except (FetchError, NotADocument) as e:
            log(con, url, "실패", str(e))
            echo(f"  ✗ {url}: {e}")
    return n
