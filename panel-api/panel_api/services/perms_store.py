from typing import Any, Dict, Iterable

from panel_api.core.repo import ensure_repo_root

ensure_repo_root()
from connect import runtime as connect_runtime  # noqa: E402


def load_perms() -> Dict[str, Any]:
    return connect_runtime.load_perms()


def save_perms(payload: Any, *, replace: bool) -> Dict[str, Any]:
    return connect_runtime.save_perms(payload, replace=replace)


def remove_perms(ids: Iterable[Any]) -> Dict[str, Any]:
    return connect_runtime.remove_perms(ids)
