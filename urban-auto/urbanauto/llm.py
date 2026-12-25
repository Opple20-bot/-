"""ChatGPT(OpenAI) 연계. 수치 계산은 맡기지 않고 문장 작성에만 쓴다.

- API 키가 있으면 Responses API를 호출한다.
- 키가 없거나 외부 전송이 금지된 과업이면 make_prompt() 결과를 사람이 검토해 ChatGPT에 붙여넣는다.
- 어느 경우든 check_numbers()로 문장 속 수치를 산출값과 대조한다.
- 외부로 나가는 것은 metric(집계 수치)뿐이다. 필지·지번·소유 정보는 보내지 않는다.
"""
from __future__ import annotations

import re

from .config import Settings
from .errors import ProviderError

RULES = """너는 도시계획 보고서 문장을 다듬는 편집자다.
- 아래 '산출값'에 있는 수치만 쓴다. 새 수치를 만들거나 다시 계산하지 않는다.
- 산출값에 없는 법령·사례·전망을 덧붙이지 않는다.
- 개조식, 명사형 종결로 쓴다. 한 항목은 한 문장이다.
- 판단이 필요한 부분은 '[담당자 확인]'으로 표시한다."""


def _fmt(m: dict) -> str:
    v, unit = m.get("value"), m.get("unit", "")
    if v is None:
        return m.get("text") or "산출 불가"
    if unit == "년":
        return f"{v:.0f}년"
    digits = 0 if unit in ("㎡", "백만원", "세대", "인", "필지", "건") else 3 if unit == "" else 1
    text = f"{v:,.{digits}f}{unit}"
    return f"{text} ({m['text']})" if m.get("text") else text


def make_prompt(metrics: list[dict], task: str) -> str:
    facts = "\n".join(f"- {m['label']}: {_fmt(m)} [출처: {m['source']}]" for m in metrics)
    return f"{RULES}\n\n## 작성할 내용\n{task}\n\n## 산출값\n{facts}\n"


# 문장 단위 → (산출값 단위, 배수). 문장값 × 배수 = 산출값
_UNITS = {"㎡": ("㎡", 1), "m²": ("㎡", 1), "만㎡": ("㎡", 1e4), "ha": ("㎡", 1e4), "백만원": ("백만원", 1),
          "억원": ("백만원", 100), "억": ("백만원", 100), "조원": ("백만원", 1e6), "세대": ("세대", 1), "인/ha": ("인/ha", 1),
          "인": ("인", 1), "명": ("인", 1), "필지": ("필지", 1), "건": ("건", 1), "%": ("%", 1), "퍼센트": ("%", 1), "년": ("년", 1)}
_NUM = re.compile(r"(?<![\d.])([-−△]?\d[\d,]*(?:\.\d+)?)\s*(" + "|".join(sorted(map(re.escape, _UNITS), key=len, reverse=True)) + r")?")
_SKIP = re.compile(r"제\s*\d+\s*(?:조(?:\s*의\s*\d+)?|항|호|장|절)|별표\s*\d+|^\s*\d+[.)]\s", re.M)


def check_numbers(text: str, metrics: list[dict]) -> list[dict]:
    """산출값과 일치하지 않는 수치를 돌려준다. 표시 자릿수만큼의 반올림은 허용한다."""
    body = _SKIP.sub(" ", text)
    facts = [(abs(m["value"]), m.get("unit", ""), m["label"]) for m in metrics if m.get("value") is not None]
    bad = []
    for m in _NUM.finditer(body):
        raw, unit = m[1], m[2]
        number = abs(float(raw.replace(",", "").replace("−", "-").replace("△", "-")))
        decimals = len(raw.split(".")[1]) if "." in raw else 0
        base, mult = _UNITS.get(unit, (None, 1))
        tol = 0.5 * 10 ** -decimals * mult * (1 + 1e-9)
        if not any((base is None or u == base) and abs(v - number * mult) <= tol for v, u, _ in facts):
            s = max(0, m.start() - 15)
            bad.append({"수치": m[0].strip(), "문맥": body[s:m.end() + 15].replace("\n", " ").strip()})
    return bad


def generate(settings: Settings, metrics: list[dict], task: str, client=None) -> dict:
    model = settings.require("llm_model", "URBANAUTO_LLM_MODEL")
    if client is None:
        key = settings.require("openai_key", "OPENAI_API_KEY")
        try:
            from openai import OpenAI
        except ImportError:
            raise ProviderError("openai 패키지가 없습니다. pip install 'urbanauto[llm]' 로 설치하세요.")
        client = OpenAI(api_key=key, timeout=60, max_retries=2)
    try:
        res = client.responses.create(model=model, input=make_prompt(metrics, task))
    except Exception as e:
        raise ProviderError(f"OpenAI 호출 실패: {type(e).__name__}: {str(e)[:200]}")
    text = (res.output_text or "").strip()
    if not text:
        raise ProviderError("OpenAI가 빈 응답을 보냈습니다.")
    return {"text": text, "unverified": check_numbers(text, metrics)}
