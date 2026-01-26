from typing import Any, Dict

from fastapi import APIRouter, Body, Depends

from panel_api.core.auth import require_api_key
from panel_api.core.errors import ApiError


router = APIRouter(prefix="/panel", tags=["panel"], dependencies=[Depends(require_api_key)])


@router.get("/")
def panel_root() -> Dict[str, Any]:
    raise ApiError(
        status=501,
        code="not_implemented",
        message="/panel API nao implementada. Edite panel_api/modules/panel.py.",
    )


@router.post("/actions")
def panel_actions(payload: Dict[str, Any] = Body(...)) -> Dict[str, Any]:
    _ = payload
    raise ApiError(
        status=501,
        code="not_implemented",
        message="/panel actions nao implementadas. Edite panel_api/modules/panel.py.",
    )
