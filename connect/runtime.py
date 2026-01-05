import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, Tuple


ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = ROOT / "config.json"
PERMS_PATH = ROOT / "Database" / "perms.json"
STATE_PATH = ROOT / "connect" / "state.json"


def _load_json(path: Path, default: Any) -> Any:
    try:
        with path.open("r", encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, type(default)) else default
    except Exception:
        return default


def _atomic_write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = path.with_suffix(path.suffix + ".tmp")
    with tmp_path.open("w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=4, ensure_ascii=True)
    tmp_path.replace(path)


def _deep_merge(base: Dict[str, Any], updates: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(base)
    for key, value in updates.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_config() -> Dict[str, Any]:
    return _load_json(CONFIG_PATH, {})


def save_config(updates: Dict[str, Any], *, replace: bool = False) -> Dict[str, Any]:
    if not isinstance(updates, dict):
        raise ValueError("config payload must be a JSON object")
    if replace:
        payload = dict(updates)
    else:
        payload = _deep_merge(load_config(), updates)
    _atomic_write_json(CONFIG_PATH, payload)
    return payload


def load_perms() -> Dict[str, str]:
    return _load_json(PERMS_PATH, {})


def _normalize_ids(raw: Iterable[Any]) -> Iterable[str]:
    for entry in raw:
        text = str(entry).strip()
        if text:
            yield text


def normalize_perms(payload: Any) -> Dict[str, str]:
    if isinstance(payload, dict):
        ids = payload.keys()
    elif isinstance(payload, list):
        ids = payload
    else:
        ids = []
    return {value: value for value in _normalize_ids(ids)}


def save_perms(payload: Any, *, replace: bool = True) -> Dict[str, str]:
    if replace:
        perms = normalize_perms(payload)
    else:
        current = load_perms()
        current.update(normalize_perms(payload))
        perms = current
    _atomic_write_json(PERMS_PATH, perms)
    return perms


def remove_perms(ids: Iterable[Any]) -> Dict[str, str]:
    current = load_perms()
    for value in _normalize_ids(ids):
        current.pop(value, None)
    _atomic_write_json(PERMS_PATH, current)
    return current


def _is_truthy(value: Any) -> bool:
    return bool(str(value).strip())


def _is_valid_server(value: Any) -> bool:
    try:
        return int(str(value)) > 0
    except Exception:
        return False


def get_status() -> Dict[str, Any]:
    config = load_config()
    perms = load_perms()
    missing = []

    if not _is_truthy(config.get("token")):
        missing.append("token")
    if not _is_truthy(config.get("owner")):
        missing.append("owner")
    if not _is_valid_server(config.get("server")):
        missing.append("server")

    perms_count = len(perms) if isinstance(perms, dict) else 0
    perms_ready = perms_count > 0

    state = _load_json(STATE_PATH, {})
    pending = bool(missing) or not perms_ready
    return {
        "pending": pending,
        "missing": missing,
        "config": {
            "token": bool(_is_truthy(config.get("token"))),
            "owner": bool(_is_truthy(config.get("owner"))),
            "server": bool(_is_valid_server(config.get("server"))),
        },
        "perms": {"configured": perms_ready, "count": perms_count},
        "state": state,
    }


def update_state(fields: Dict[str, Any]) -> Dict[str, Any]:
    state = _load_json(STATE_PATH, {})
    state.update(fields)
    _atomic_write_json(STATE_PATH, state)
    return state


def mark_boot(pending: bool) -> Dict[str, Any]:
    return update_state(
        {
            "pid": os.getpid(),
            "pending": pending,
            "last_boot": datetime.utcnow().isoformat() + "Z",
            "bot_ready": False,
        }
    )


def mark_ready() -> Dict[str, Any]:
    return update_state(
        {
            "pending": False,
            "bot_ready": True,
            "last_ready": datetime.utcnow().isoformat() + "Z",
        }
    )
