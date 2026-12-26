"""공공기관 서버용 내려받기. 요청 간격·재시도·robots.txt를 지킨다."""
from __future__ import annotations

import re
import time
import urllib.robotparser
from email.message import Message
from urllib.parse import unquote, urlsplit

import requests

AGENT = "plan-review/0.1 (urban planning document collector)"


class FetchError(RuntimeError):
    pass


class Client:
    def __init__(self, delay: float = 2.0, tries: int = 5, timeout=(15, 120), sleep=time.sleep, session=None):
        self.delay, self.tries, self.timeout, self.sleep = delay, tries, timeout, sleep
        self.s = session or requests.Session()
        self.s.headers["User-Agent"] = AGENT
        self._last: dict[str, float] = {}
        self._robots: dict[str, urllib.robotparser.RobotFileParser] = {}

    def _raw(self, url, **kw):
        host = urlsplit(url).netloc
        err = None
        for n in range(self.tries):
            wait = self.delay - (time.monotonic() - self._last.get(host, -1e9))
            if wait > 0:
                self.sleep(wait)
            try:
                r = self.s.get(url, timeout=self.timeout, **kw)
                size = r.headers.get("Content-Length", "")
                cut = size.isdigit() and not r.headers.get("Content-Encoding") and len(r.content) != int(size)
                if r.status_code not in (429, 500, 502, 503, 504) and not cut:
                    return r
                err = "내려받기 중 끊김" if cut else f"HTTP {r.status_code}"
                try:
                    pause = float(r.headers.get("Retry-After", ""))
                except ValueError:
                    pause = 2 ** (n + 1)
            except (requests.ConnectionError, requests.Timeout, requests.exceptions.ChunkedEncodingError) as e:
                err, pause = f"{type(e).__name__}", 2 ** (n + 1)
            finally:
                self._last[host] = time.monotonic()
            if n + 1 < self.tries:
                self.sleep(min(pause, 60))
        raise FetchError(f"{host} 접속 실패({err}, {self.tries}회 시도). 일부 정부 사이트는 해외 IP를 막으므로 국내망에서 실행하세요.")

    def allowed(self, url: str) -> bool:
        u = urlsplit(url)
        base = f"{u.scheme}://{u.netloc}"
        if base not in self._robots:
            r = self._raw(base + "/robots.txt")
            rp = urllib.robotparser.RobotFileParser()
            html = "html" in r.headers.get("Content-Type", "").lower()
            rp.parse([] if r.status_code >= 400 or html else r.text.splitlines())
            self._robots[base] = rp
        return self._robots[base].can_fetch(AGENT, url)

    def get(self, url: str, robots: bool = True, **kw) -> requests.Response:
        if urlsplit(url).scheme not in ("http", "https"):
            raise FetchError("http/https 주소만 받을 수 있습니다.")
        if robots and not self.allowed(url):
            raise FetchError(f"robots.txt가 자동수집을 금지한 주소입니다. 브라우저에서 직접 받아 등록하세요: {url}")
        r = self._raw(url, **kw)
        if r.status_code != 200:
            raise FetchError(f"HTTP {r.status_code}: {url}")
        return r


def filename(r: requests.Response) -> str:
    cd = r.headers.get("Content-Disposition", "")
    if cd:
        m = Message()
        m["Content-Disposition"] = cd
        name = m.get_filename()
        if name:
            # requests는 헤더를 latin-1로 읽는다. 국내 서버는 UTF-8 또는 CP949 원시 바이트를 보내는 일이 많다.
            for enc in ("utf-8", "cp949"):
                try:
                    name = name.encode("latin-1").decode(enc)
                    break
                except (UnicodeEncodeError, UnicodeDecodeError):
                    continue
            name = unquote(name)
            return re.split(r"[\\/]", name)[-1].strip() or "download"
    return unquote(urlsplit(r.url).path.rsplit("/", 1)[-1]) or "download"
