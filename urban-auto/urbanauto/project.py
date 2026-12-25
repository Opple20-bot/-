"""프로젝트 설정 파일(YAML) 한 개로 P1~P5를 순서대로 실행한다."""
from __future__ import annotations

from pathlib import Path

import yaml

from . import p1_law, p2_parcel, p3_landuse, p4_feasibility, p5_report
from .config import Settings
from .db import Database
from .errors import InputError, UrbanAutoError

STEPS = ("parcel", "landuse", "law", "feasibility", "report")


def load(path: str | Path) -> dict:
    path = Path(path)
    if not path.is_file():
        raise InputError(f"설정 파일이 없습니다: {path}")
    try:
        cfg = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except yaml.YAMLError as e:
        raise InputError(f"설정 파일 문법 오류: {e}")
    if not isinstance(cfg, dict) or not {"name", "kind"} <= set(cfg):
        raise InputError("설정 파일에 name(사업명)과 kind(사업 유형)가 필요합니다.")
    cfg["_dir"] = path.resolve().parent
    return cfg


def _path(cfg: dict, p):
    return None if not p else (Path(p) if Path(p).is_absolute() else cfg["_dir"] / p)


def execute(cfg: dict, settings: Settings, steps=STEPS, log=print) -> dict:
    """단계별로 실행한다. 앞 단계가 실패하면 그 결과에 의존하는 뒤 단계가 틀린 값을 쓰지 않도록 멈춘다."""
    if unknown := set(steps) - set(STEPS):
        raise InputError(f"알 수 없는 단계: {', '.join(sorted(unknown))}")
    db = Database(settings.db_path)
    results: dict = {}
    # 채택 대안: 법령·사업성·보고서가 모두 같은 대안을 쓰도록 여기서 한 번만 정한다
    names = list((cfg.get("landuse") or {}).get("scenarios") or {})
    chosen = cfg.get("scenario") or (names[0] if names else None)
    if names and chosen not in names:
        raise InputError(f"채택 대안 '{chosen}'이(가) 대안 목록에 없습니다: {', '.join(names)}")
    pid = db.ensure_project(cfg["name"], cfg["kind"], chosen)
    out = settings.out_dir(cfg["name"])
    for step in STEPS:                      # 정해진 순서를 지킨다
        section = cfg.get(step)
        if step not in steps or (section is None and step not in ("law", "report")):
            continue
        section = section or {}
        try:
            if step == "parcel":
                vw = None
                if section.get("source") == "vworld":
                    from .providers import VWorldClient
                    vw = VWorldClient(settings)
                results[step] = p2_parcel.run(
                    db, pid, out, _path(cfg, section["boundary"]), _path(cfg, section.get("parcels")),
                    section.get("epsg", 5186), section.get("boundary_layer"), section.get("scale", 1.0),
                    section.get("sliver", 1.0), section.get("columns"), _path(cfg, section.get("attributes")),
                    _path(cfg, section.get("zoning")), section.get("zone_column"), vw)
            elif step == "landuse":
                dxf = section.get("dxf")
                if dxf:
                    dxf = {**dxf, "path": _path(cfg, dxf["path"])}
                results[step] = p3_landuse.run(db, pid, out, cfg["kind"], section["scenarios"], section.get("total_area"), dxf)
            elif step == "feasibility":
                results[step] = p4_feasibility.run(db, pid, out, {"landuse_scenario": chosen, **section})
            elif step == "report":
                results[step] = p5_report.run(db, pid, cfg["name"], out, chosen, _path(cfg, section.get("template")))
            elif step == "law":
                results[step] = _law(db, pid, out, cfg, chosen)
        except KeyError as e:
            msg = f"[{step}] 설정 항목 {e} 이(가) 없습니다."
            db.save_error(pid, step, {}, msg)
            raise InputError(msg) from e
        except UrbanAutoError as e:
            db.save_error(pid, step, {}, str(e))
            raise type(e)(f"[{step}] {e}") from e
        log(f"완료: {step}")
    return {"out": out, "project_id": pid, "results": results}


def _law(db: Database, pid: int, out: Path, cfg: dict, scenario: str | None) -> dict:
    """면적은 설정값 → 토지이용계획 → 토지조서 순으로 있는 값을 쓴다."""
    section = cfg.get("law") or {}
    lu, pc = db.latest(pid, "landuse", scenario), db.latest(pid, "parcel")
    area = section.get("area") or (lu and lu["metrics"]["landuse.area"]["value"]) or (pc and pc["metrics"]["parcel.area"]["value"])
    if not area:
        raise InputError("사업면적을 알 수 없습니다. law.area를 넣거나 토지조서·토지이용계획을 먼저 실행하세요.")
    units = section.get("units", lu["metrics"]["landuse.units"]["value"] if lu else None)
    for f in section.get("import", []):
        p1_law.import_law_file(db, _path(cfg, f))
    return p1_law.run(db, pid, out, cfg["kind"], area, units, [tuple(x) for x in section.get("articles", [])])
