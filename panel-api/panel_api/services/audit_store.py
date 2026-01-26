from typing import Any, Dict, List, Optional

from panel_api.core.repo import ensure_repo_root

ensure_repo_root()
from Functions.Auditoria import (  # noqa: E402
    clear_audit_logs,
    list_audit_logs,
    load_audit_config,
    log_audit_event,
    save_audit_config,
)


def load_config() -> Dict[str, Any]:
    return load_audit_config()


def save_config(payload: Dict[str, Any]) -> Dict[str, Any]:
    return save_audit_config(payload)


def list_logs() -> List[Dict[str, Any]]:
    return list_audit_logs()


def clear_logs() -> None:
    clear_audit_logs()


async def write_test_log(label: Optional[str] = None) -> Optional[Dict[str, Any]]:
    return await log_audit_event(
        action="api.test",
        category="auditoria",
        label=label or "Teste de auditoria",
        target={"type": "auditoria", "id": "panel-api"},
        severity="success",
        source="panel-api",
    )
