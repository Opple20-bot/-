"""외부 공공 API 클라이언트.

검증 상태(2026-12-25)
- 요청 주소·변수·응답 필드는 공식 안내의 존재와 공개 라이브러리 소스(PublicDataReader 1.1.1,
  korean-law-mcp)의 실제 호출부로 확인했다.
- 개발 환경의 네트워크 제한으로 실제 서버 응답 시험은 하지 못했다. 키 발급 후
  `urbanauto check-api` 로 1회 확인하고 사용한다.
"""
from __future__ import annotations

import json
import re
import time
import xml.etree.ElementTree as ET

import requests

from .config import Settings
from .errors import InputError, ProviderError

TIMEOUT = 20
RETRY_STATUS = {429, 500, 502, 503, 504}
_SECRET = re.compile(r"((?:serviceKey|key|OC)=)[^&\s]+", re.I)


def redact(text: str) -> str:
    """오류 메시지·로그에 인증키가 남지 않게 가린다."""
    return _SECRET.sub(r"\1***", str(text))


def http_get(url: str, params: dict, session=None, retries: int = 3, sleep=time.sleep) -> requests.Response:
    session = session or requests
    last = ""
    for attempt in range(retries):
        try:
            res = session.get(url, params=params, timeout=TIMEOUT)
        except requests.RequestException as e:
            last = redact(e)
        else:
            if res.status_code == 200:
                return res
            last = f"HTTP {res.status_code}"
            if res.status_code not in RETRY_STATUS:
                break
        if attempt < retries - 1:
            sleep(2 ** attempt)
    raise ProviderError(f"{url} 호출 실패: {last}")


def _as_list(x) -> list:
    return x if isinstance(x, list) else [] if x is None else [x]


# ── 법제처 국가법령정보 공동활용 ─────────────────────────
class LawClient:
    BASE = "https://www.law.go.kr/DRF"

    def __init__(self, settings: Settings, session=None):
        self.oc = settings.require("law_oc", "LAW_OC")
        self.session = session

    def search(self, name: str) -> list[dict]:
        res = http_get(f"{self.BASE}/lawSearch.do",
                       {"OC": self.oc, "target": "law", "type": "XML", "query": name, "display": 100}, self.session)
        try:
            root = ET.fromstring(res.content)
        except ET.ParseError:
            raise ProviderError("법제처가 XML이 아닌 응답을 보냈습니다. OC 값과 활용신청(IP·도메인 등록) 상태를 확인하세요.")
        fields = {"name": "법령명한글", "law_id": "법령ID", "mst": "법령일련번호", "promulgated": "공포일자",
                  "effective": "시행일자"}
        return [{k: (item.findtext(tag) or "").strip() for k, tag in fields.items()} for item in root.iter("law")]

    def fetch(self, name: str) -> dict:
        """법령명이 정확히 일치하는 현행 법령의 전문을 가져온다. 유사 법령으로 대체하지 않는다."""
        key = name.replace(" ", "")
        hits = [h for h in self.search(name) if h["name"].replace(" ", "") == key]
        if not hits:
            raise InputError(f"'{name}'과 이름이 정확히 같은 현행 법령이 없습니다. 정식 명칭을 확인하세요.")
        hit = hits[0]
        res = http_get(f"{self.BASE}/lawService.do",
                       {"OC": self.oc, "target": "law", "type": "JSON", "MST": hit["mst"]}, self.session)
        try:
            data = res.json()
        except ValueError:
            raise ProviderError("법제처 본문 응답이 JSON이 아닙니다. 점검 중이거나 활용신청 범위를 벗어났습니다.")
        return {**hit, "articles": parse_law_json(data)}


def _flat(x) -> str:
    if isinstance(x, list):
        return "\n".join(filter(None, (_flat(i) for i in x)))
    return re.sub(r"<[^>]+>", "", str(x or "")).strip()


def parse_law_json(data: dict) -> list[dict]:
    """lawService.do JSON → [{article, title, body}]. 단일 항목이 객체로 오는 경우도 처리한다."""
    body = data.get("법령", data)
    units = _as_list((body.get("조문") or {}).get("조문단위"))
    out = []
    for u in units:
        if u.get("조문여부") != "조문":      # 장·절 제목
            continue
        no, branch = str(u.get("조문번호", "")).strip(), str(u.get("조문가지번호") or "").strip()
        label = f"제{int(no)}조" + (f"의{int(branch)}" if branch and branch != "0" else "")
        lines = [_flat(u.get("조문내용"))]
        for hang in _as_list(u.get("항")):
            lines.append(_flat(hang.get("항내용")))
            for ho in _as_list(hang.get("호")):
                lines.append(_flat(ho.get("호내용")))
                lines += [_flat(m.get("목내용")) for m in _as_list(ho.get("목"))]
            # 목이 호가 아니라 항 바로 아래로 오는 응답이 있다. 누락하지 않고 끝에 붙인다.
            lines += [_flat(m.get("목내용")) for m in _as_list(hang.get("목"))]
        out.append({"article": label, "title": _flat(u.get("조문제목")), "body": "\n".join(x for x in lines if x)})
    if not out:
        raise ProviderError("응답에서 조문을 찾지 못했습니다. 응답 구조가 바뀌었을 수 있으니 저장하지 않았습니다.")
    return out


# ── 브이월드 2D데이터 API ────────────────────────────────
class VWorldClient:
    URL = "https://api.vworld.kr/req/data"
    CADASTRE = "LP_PA_CBND_BUBUN"                      # 연속지적도
    ZONING = {"도시지역": "LT_C_UQ111", "관리지역": "LT_C_UQ112"}

    def __init__(self, settings: Settings, session=None):
        self.key = settings.require("vworld_key", "VWORLD_KEY")
        self.domain = settings.vworld_domain
        self.session = session

    def features(self, layer: str, bbox: tuple[float, float, float, float], crs: str = "EPSG:5186",
                 max_pages: int = 100) -> dict:
        """bbox(minx,miny,maxx,maxy)와 겹치는 피처를 GeoJSON FeatureCollection으로 반환."""
        params = {"service": "data", "request": "GetFeature", "data": layer, "key": self.key, "format": "json",
                  "geomFilter": "BOX(" + ",".join(f"{v:.3f}" for v in bbox) + ")", "crs": crs, "size": 1000, "page": 1}
        if self.domain:
            params["domain"] = self.domain
        feats: list = []
        while True:
            try:
                body = http_get(self.URL, params, self.session).json()["response"]
            except (ValueError, KeyError):
                raise ProviderError("브이월드 응답 형식이 예상과 다릅니다.")
            status = body.get("status")
            if status == "NOT_FOUND":
                break
            if status != "OK":
                raise ProviderError(f"브이월드 오류: {redact(json.dumps(body.get('error', body), ensure_ascii=False))[:300]}")
            feats += body["result"]["featureCollection"]["features"]
            total = int(body.get("page", {}).get("total", 1))
            if params["page"] >= total:
                break
            if params["page"] >= max_pages:      # 일부만 받은 채 면적을 계산하면 조용한 오답이 된다
                raise ProviderError(f"필지가 {max_pages}쪽을 넘습니다. 구역을 나눠 조회하세요.")
            params["page"] += 1
        return {"type": "FeatureCollection", "features": feats}


# ── 공공데이터포털(국토교통부) ────────────────────────────
class MolitClient:
    LAND = "https://apis.data.go.kr/1613000/RTMSDataSvcLandTrade/getRTMSDataSvcLandTrade"
    BUILDING = "https://apis.data.go.kr/1613000/BldRgstHubService/getBrTitleInfo"

    def __init__(self, settings: Settings, session=None):
        self.key = settings.require("data_go_kr_key", "DATA_GO_KR_KEY")
        self.session = session

    def _items(self, url: str, params: dict, rows: int) -> list[dict]:
        out: list[dict] = []
        page = 1
        while True:
            res = http_get(url, {"serviceKey": self.key, "numOfRows": rows, "pageNo": page, **params}, self.session)
            try:
                root = ET.fromstring(res.content)
            except ET.ParseError:
                raise ProviderError("공공데이터포털이 XML이 아닌 응답을 보냈습니다.")
            code = (root.findtext(".//resultCode") or root.findtext(".//returnReasonCode") or "").strip()
            if code not in ("00", "000"):
                msg = root.findtext(".//resultMsg") or root.findtext(".//returnAuthMsg") or "알 수 없는 오류"
                raise ProviderError(f"공공데이터포털 오류 {code}: {redact(msg)}")
            items = [{c.tag: (c.text or "").strip() for c in it} for it in root.iter("item")]
            out += items
            if not items or len(out) >= int(root.findtext(".//totalCount") or 0):
                return out
            page += 1

    def land_trades(self, sigungu5: str, yyyymm: str) -> list[dict]:
        """토지 매매 실거래. 해제 신고 건은 제외하고 ㎡당 단가를 붙인다."""
        if not re.fullmatch(r"\d{5}", sigungu5) or not re.fullmatch(r"\d{6}", yyyymm):
            raise InputError("시군구코드는 5자리, 계약월은 YYYYMM 6자리 숫자여야 합니다.")
        out = []
        for r in self._items(self.LAND, {"LAWD_CD": sigungu5, "DEAL_YMD": yyyymm}, 1000):
            if r.get("cdealType", "").upper() == "O":
                continue
            amount = float(r["dealAmount"].replace(",", "")) * 10_000
            area = float(r["dealArea"].replace(",", ""))
            out.append({**r, "amount_won": amount, "won_per_m2": amount / area if area else None})
        return out

    def building_titles(self, pnu: str) -> list[dict]:
        """건축물대장 표제부. PNU 토지구분(1 일반, 2 산)을 대장 코드(0 대지, 1 산)로 바꿔 호출한다."""
        if not re.fullmatch(r"\d{10}[12]\d{8}", pnu):
            raise InputError(f"PNU 형식이 아닙니다: {pnu}")
        return self._items(self.BUILDING, {
            "sigunguCd": pnu[:5], "bjdongCd": pnu[5:10], "platGbCd": str(int(pnu[10]) - 1),
            "bun": pnu[11:15], "ji": pnu[15:19]}, 100)
