from typing import Any, Dict, Optional

from fastapi import APIRouter, Body, Depends, Query

from panel_api.core.auth import require_api_key
from panel_api.core.errors import ApiError
from panel_api.core.merge import deep_merge
from panel_api.core.response import ok
from panel_api.services import audit_store


router = APIRouter(prefix="/auditoria", tags=["auditoria"], dependencies=[Depends(require_api_key)])


@router.get("/config")
def auditoria_config_get() -> Dict[str, Any]:
    return ok(audit_store.load_config())


@router.put("/config")
def auditoria_config_put(
    payload: Dict[str, Any] = Body(...),
    merge: bool = Query(True),
) -> Dict[str, Any]:
    if not isinstance(payload, dict):
        raise ApiError(status=400, code="invalid_payload", message="Payload precisa ser objeto JSON.")
    data = deep_merge(audit_store.load_config(), payload) if merge else payload
    saved = audit_store.save_config(data)
    return ok(saved)


@router.get("/logs")
def auditoria_logs_get(
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
) -> Dict[str, Any]:
    logs = audit_store.list_logs()
    logs_sorted = list(reversed(logs))
    items = logs_sorted[offset : offset + limit]
    return ok({"items": items, "total": len(logs), "limit": limit, "offset": offset})


@router.delete("/logs")
def auditoria_logs_clear() -> Dict[str, Any]:
    count = len(audit_store.list_logs())
    audit_store.clear_logs()
    return ok({"cleared": count})


@router.post("/logs/test")
async def auditoria_logs_test(label: Optional[str] = Body(None, embed=True)) -> Dict[str, Any]:
    entry = await audit_store.write_test_log(label=label)
    return ok({"created": bool(entry), "entry": entry})
