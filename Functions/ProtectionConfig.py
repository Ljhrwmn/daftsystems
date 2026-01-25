import json
from pathlib import Path
from typing import Any, Dict

from Functions.Auditoria import audit_write_json
PROTECTION_DB_PATH = Path("Database/Server/protection.json")


def _default_db() -> Dict[str, Any]:
    return {
        "enabled": True,
        "immunity_roles": [],
        "punishment_default": "remover_cargos",
        "logs": {
            "roles": "",
            "channels": "",
            "server": "",
            "permissions": "",
            "mentions": "",
            "bots": "",
            "webhooks": "",
            "member_roles": "",
        },
        "modules": {
            "roles": {"enabled": False},
            "channels": {"enabled": False},
            "server": {"enabled": False},
            "permissions": {"enabled": False},
            "mentions": {"enabled": False},
            "bots": {"enabled": False, "whitelist": []},
            "webhooks": {"enabled": False, "whitelist": []},
            "member_roles": {"enabled": False, "allowed_roles": []},
        },
    }


def _merge_defaults(defaults: Dict[str, Any], current: Dict[str, Any]) -> Dict[str, Any]:
    merged = dict(defaults)
    for key, value in current.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_defaults(merged[key], value)
        else:
            merged[key] = value
    return merged


def load_protection_db() -> Dict[str, Any]:
    if not PROTECTION_DB_PATH.exists():
        save_protection_db(_default_db())
        return _default_db()

    with PROTECTION_DB_PATH.open("r") as file:
        current = json.load(file)

    merged = _merge_defaults(_default_db(), current if isinstance(current, dict) else {})
    if merged != current:
        save_protection_db(merged)
    return merged


def save_protection_db(db: Dict[str, Any]) -> None:
    def _writer(path: str, payload: Dict[str, Any]) -> None:
        PROTECTION_DB_PATH.parent.mkdir(parents=True, exist_ok=True)
        with PROTECTION_DB_PATH.open("w") as file:
            json.dump(payload, file, indent=4)

    audit_write_json(str(PROTECTION_DB_PATH), db, writer=_writer)
