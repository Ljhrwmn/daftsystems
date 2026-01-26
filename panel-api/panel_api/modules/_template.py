from typing import Any, Dict

from fastapi import APIRouter, Body, Depends

from panel_api.core.auth import require_api_key
from panel_api.core.errors import ApiError
from panel_api.core.response import ok

# Copie este arquivo e renomeie para criar um novo modulo.

MODULE_ID = "exemplo"
router = APIRouter(prefix="/exemplo", tags=["exemplo"], dependencies=[Depends(require_api_key)])


@router.get("/")
def exemplo_get() -> Dict[str, Any]:
    return ok({"status": "ok"})


@router.post("/")
def exemplo_post(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    _ = payload
    raise ApiError(status=501, code="not_implemented", message="Implemente a logica aqui.")
