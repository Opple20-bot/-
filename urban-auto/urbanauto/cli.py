"""명령줄 실행기. 정상 0, 업무 오류 1, 사용법 오류 2로 종료한다."""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import demo, p1_law, p5_report, project
from .config import get_settings
from .db import Database
from .errors import InputError, UrbanAutoError


def _metrics(db: Database, name: str) -> list[dict]:
    for p in db.projects():
        if p["name"] == name:
            return p5_report.collect_metrics(db, p["id"], p["scenario"])
    raise InputError(f"'{name}' 프로젝트가 없습니다. 있는 프로젝트: {', '.join(p['name'] for p in db.projects()) or '없음'}")


def cmd_demo(a, s):
    path = demo.create(s.home / "demo")
    print(f"시연 자료: {path.parent}")
    a.config, a.steps = path, None
    cmd_run(a, s)


def cmd_run(a, s):
    res = project.execute(project.load(a.config), s, a.steps.split(",") if a.steps else project.STEPS)
    rep = res["results"].get("report")
    for w in (rep or {}).get("warnings", []):
        print(f"확인 필요: {w}")
    print(f"산출물: {res['out']}")


def cmd_law_sync(a, s):
    from .providers import LawClient
    db = Database(s.db_path)
    rows = p1_law.update_watchlist(db, LawClient(s), a.names or None)
    for r in rows:
        print(f"{r['법령']}: {r['결과']}" + (f" (시행 {r['시행일']}, 변경 조문 {r['변경 조문']}개)" if r["시행일"] else ""))
    if not rows:
        print("등록된 법령이 없습니다. 법령 이름을 함께 입력하세요.")
    if any(r["결과"].startswith("실패") for r in rows):
        raise UrbanAutoError("일부 법령을 갱신하지 못했습니다.")


def cmd_cite(a, s):
    bad = 0
    for r in p1_law.check_citations(Database(s.db_path), Path(a.file).read_text(encoding="utf-8-sig")):
        bad += r["결과"] != "확인"
        print(f"[{r['결과']}] {r['법령']} {r['조문']} {r['제목']}")
    if bad:
        raise UrbanAutoError(f"확인되지 않은 인용 {bad}건")


def cmd_prompt(a, s):
    from . import llm
    db = Database(s.db_path)
    print(llm.make_prompt(_metrics(db, a.project), a.task))


def cmd_check_text(a, s):
    from . import llm
    db = Database(s.db_path)
    bad = llm.check_numbers(Path(a.file).read_text(encoding="utf-8-sig"), _metrics(db, a.project))
    for b in bad:
        print(f"산출값과 불일치: {b['수치']}  …{b['문맥']}…")
    if bad:
        raise UrbanAutoError(f"근거 없는 수치 {len(bad)}건")
    print("모든 수치가 산출값과 일치합니다.")


def cmd_check_api(a, s):
    """키 발급 후 1회 실행. 실제 응답이 코드의 가정과 맞는지 확인한다."""
    from .providers import LawClient, MolitClient, VWorldClient
    tests = {
        "법제처": lambda: f"조문 {len(LawClient(s).fetch('도시개발법')['articles'])}개",
        "브이월드": lambda: f"필지 {len(VWorldClient(s).features('LP_PA_CBND_BUBUN', (198000, 551900, 198100, 552000))['features'])}개",
        "실거래가": lambda: f"토지 거래 {len(MolitClient(s).land_trades('41131', '202506'))}건"}
    fail = 0
    for name, fn in tests.items():
        try:
            print(f"[정상] {name}: {fn()}")
        except (UrbanAutoError, KeyError, ValueError) as e:
            fail += 1
            print(f"[실패] {name}: {e}")
    if fail:
        raise UrbanAutoError(f"{fail}개 API를 확인하세요.")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="urbanauto", description="도시계획 업무 통합 자동화")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("demo", help="가상 자료로 전체 과정을 시연").set_defaults(fn=cmd_demo)
    p = sub.add_parser("run", help="설정 파일(project.yaml) 실행")
    p.add_argument("config")
    p.add_argument("--steps", help="쉼표로 구분: " + ",".join(project.STEPS))
    p.set_defaults(fn=cmd_run)
    p = sub.add_parser("law-sync", help="법령을 내려받고 개정 여부 확인")
    p.add_argument("names", nargs="*")
    p.set_defaults(fn=cmd_law_sync)
    p = sub.add_parser("cite", help="문서(txt)의 법령 인용 검증")
    p.add_argument("file")
    p.set_defaults(fn=cmd_cite)
    p = sub.add_parser("prompt", help="ChatGPT에 붙여넣을 요청문 출력")
    p.add_argument("project")
    p.add_argument("--task", default="검토 결과를 5개 항목으로 요약하라.")
    p.set_defaults(fn=cmd_prompt)
    p = sub.add_parser("check-text", help="문서(txt)의 수치를 산출값과 대조")
    p.add_argument("project")
    p.add_argument("file")
    p.set_defaults(fn=cmd_check_text)
    sub.add_parser("check-api", help="공공 API 연결 확인").set_defaults(fn=cmd_check_api)
    a = ap.parse_args(argv)
    s = get_settings()
    for noisy in ("ezdxf", "pyogrio", "fontTools"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    logging.basicConfig(filename=s.home / "urbanauto.log", level=logging.INFO, encoding="utf-8",
                        format="%(asctime)s %(levelname)s %(message)s")
    try:
        a.fn(a, s)
        logging.info("완료 %s", a.cmd)
        return 0
    except UrbanAutoError as e:
        logging.warning("%s: %s", a.cmd, e)
        print(f"오류: {e}", file=sys.stderr)
        return 1
    except Exception:
        logging.exception("예상하지 못한 오류 %s", a.cmd)
        print(f"예상하지 못한 오류입니다. 로그를 확인하세요: {s.home / 'urbanauto.log'}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
