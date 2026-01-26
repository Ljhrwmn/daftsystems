from typing import Any, Dict, List

from fastapi import APIRouter, Body, Depends, Query

from panel_api.core.auth import require_api_key
from panel_api.core.errors import ApiError
from panel_api.core.response import ok
from panel_api.services import perms_store


router = APIRouter(prefix="/perms", tags=["perms"], dependencies=[Depends(require_api_key)])


def _normalize_ids(payload: Any) -> List[str]:
    if isinstance(payload, dict):
        payload = payload.get("ids")
    if not isinstance(payload, list):
        raise ApiError(status=400, code="invalid_payload", message="Informe uma lista de ids.")
    ids = [str(item).strip() for item in payload if str(item).strip()]
    if not ids:
        raise ApiError(status=400, code="invalid_payload", message="Lista de ids vazia.")
    return ids


@router.get("/")
def perms_get() -> Dict[str, Any]:
    return ok(perms_store.load_perms())


@router.get("/summary")
def perms_summary() -> Dict[str, Any]:
    perms = perms_store.load_perms()
    users = perms.get("users", {}) if isinstance(perms.get("users"), dict) else {}
    return ok({"count": len(users), "ids": sorted(users.keys())})


@router.put("/")
def perms_put(payload: Dict[str, Any] = Body(...), replace: bool = Query(False)) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ApiError(status=400, code="invalid_payload", message="Payload precisa ser objeto JSON.")
    updated = perms_store.save_perms(payload, replace=replace)
    return ok(updated)


@router.post("/users/add")
def perms_add(payload: Any = Body(...)) -> Dict[str, Any]:
    ids = _normalize_ids(payload)
    updated = perms_store.save_perms(ids, replace=False)
    users = updated.get("users", {}) if isinstance(updated.get("users"), dict) else {}
    return ok({"count": len(users), "ids": sorted(users.keys())})


@router.post("/users/remove")
def perms_remove(payload: Any = Body(...)) -> Dict[str, Any]:
    ids = _normalize_ids(payload)
    updated = perms_store.remove_perms(ids)
    users = updated.get("users", {}) if isinstance(updated.get("users"), dict) else {}
    return ok({"count": len(users), "ids": sorted(users.keys())})
