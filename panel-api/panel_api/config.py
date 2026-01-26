import json
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional


def _default_config_path() -> Path:
    return Path(__file__).resolve().parents[1] / "config.json"


def _load_json(path: Path) -> Dict[str, Any]:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _parse_bool(value: Optional[Any], default: bool) -> bool:
    if value is None:
        return default
    text = str(value).strip().lower()
    if text in {"1", "true", "yes", "on"}:
        return True
    if text in {"0", "false", "no", "off"}:
        return False
    return default


def _normalize_list(value: Any) -> List[str]:
    if isinstance(value, list):
        items = value
    elif isinstance(value, str):
        items = value.split(",")
    else:
        items = []
    output: List[str] = []
    for item in items:
        text = str(item).strip()
        if text and text not in output:
            output.append(text)
    return output


def _guess_repo_root(start: Path) -> Path:
    for parent in start.parents:
        if (parent / ".git").exists() or (parent / "index.py").exists():
            return parent
    return start.parents[1]


@dataclass(frozen=True)
class Settings:
    api_key: str
    allow_anonymous: bool
    cors_origins: List[str]
    request_id_header: str
    log_level: str
    strict_modules: bool
    repo_root: Path


def load_settings() -> Settings:
    config_path = Path(os.environ.get("PANEL_API_CONFIG") or _default_config_path())
    file_cfg: Dict[str, Any] = _load_json(config_path) if config_path.exists() else {}

    api_key = os.environ.get("PANEL_API_KEY") or str(file_cfg.get("api_key") or "").strip()
    allow_anonymous = _parse_bool(os.environ.get("PANEL_API_ALLOW_ANON"), bool(file_cfg.get("allow_anonymous", False)))

    cors_env = os.environ.get("PANEL_API_CORS_ORIGINS")
    cors_origins = _normalize_list(cors_env) if cors_env is not None else _normalize_list(file_cfg.get("cors_origins"))

    request_id_header = os.environ.get("PANEL_API_REQUEST_ID_HEADER") or str(file_cfg.get("request_id_header") or "X-Request-Id")
    log_level = os.environ.get("PANEL_API_LOG_LEVEL") or str(file_cfg.get("log_level") or "INFO")
    strict_modules = _parse_bool(os.environ.get("PANEL_API_STRICT_MODULES"), bool(file_cfg.get("strict_modules", True)))

    repo_root_env = os.environ.get("PANEL_API_REPO_ROOT") or file_cfg.get("repo_root")
    if repo_root_env:
        repo_root = Path(str(repo_root_env)).expanduser().resolve()
    else:
        repo_root = _guess_repo_root(Path(__file__).resolve())

    return Settings(
        api_key=api_key,
        allow_anonymous=allow_anonymous,
        cors_origins=cors_origins,
        request_id_header=request_id_header,
        log_level=log_level,
        strict_modules=strict_modules,
        repo_root=repo_root,
    )


settings = load_settings()
