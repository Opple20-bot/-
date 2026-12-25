"""환경설정. .env → 환경변수 순으로 읽고, 이미 설정된 환경변수를 우선한다."""
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigError


def load_env_file(path: Path) -> None:
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        value = value.strip().strip('"').strip("'")
        if value:
            os.environ.setdefault(key.strip(), value)


@dataclass(frozen=True)
class Settings:
    home: Path
    law_oc: str = ""
    vworld_key: str = ""
    vworld_domain: str = ""
    data_go_kr_key: str = ""
    openai_key: str = ""
    llm_model: str = ""

    @property
    def db_path(self) -> Path:
        return self.home / "urbanauto.db"

    def out_dir(self, project: str) -> Path:
        safe = "".join(c if c.isalnum() or c in "-_ " else "_" for c in project).strip()
        path = self.home / "output" / (safe or "project")
        path.mkdir(parents=True, exist_ok=True)
        return path

    def require(self, attr: str, env_name: str) -> str:
        value = getattr(self, attr)
        if not value:
            raise ConfigError(f"{env_name} 가 설정되지 않았습니다. .env 파일에 값을 넣은 뒤 다시 실행하세요.")
        return value


def get_settings(env_file: str | Path = ".env") -> Settings:
    load_env_file(Path(env_file))
    env = os.environ.get
    home = Path(env("URBANAUTO_HOME") or "workspace").resolve()
    home.mkdir(parents=True, exist_ok=True)
    return Settings(
        home=home,
        law_oc=env("LAW_OC", ""),
        vworld_key=env("VWORLD_KEY", ""),
        vworld_domain=env("VWORLD_DOMAIN", ""),
        data_go_kr_key=env("DATA_GO_KR_KEY", ""),
        openai_key=env("OPENAI_API_KEY", ""),
        llm_model=env("URBANAUTO_LLM_MODEL", ""),
    )
