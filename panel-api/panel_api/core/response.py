from typing import Any, Dict, Optional

from fastapi.responses import JSONResponse


def ok(data: Any = None, *, meta: Optional[Dict[str, Any]] = None, request_id: Optional[str] = None) -> Dict[str, Any]:
    payload: Dict[str, Any] = {"ok": True, "data": data}
    if meta:
        payload["meta"] = meta
    if request_id:
        payload["request_id"] = request_id
    return payload


def error(
    *,
    status: int,
    code: str,
    message: str,
    details: Optional[Any] = None,
    request_id: Optional[str] = None,
) -> JSONResponse:
    payload: Dict[str, Any] = {"ok": False, "error": {"code": code, "message": message}}
    if details is not None:
        payload["error"]["details"] = details
    if request_id:
        payload["request_id"] = request_id
    return JSONResponse(status_code=status, content=payload)
