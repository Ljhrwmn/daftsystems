from fastapi import Request

from panel_api.config import settings
from panel_api.core.errors import ApiError


def _extract_api_key(request: Request) -> str:
    header_key = request.headers.get("X-Api-Key")
    if header_key:
        return header_key.strip()

    auth = request.headers.get("Authorization", "")
    if auth.lower().startswith("bearer "):
        return auth.split(" ", 1)[1].strip()

    query_key = request.query_params.get("api_key")
    if query_key:
        return str(query_key).strip()

    return ""


def require_api_key(request: Request) -> None:
    if settings.allow_anonymous:
        return
    if not settings.api_key:
        raise ApiError(
            status=500,
            code="server_misconfigured",
            message="API key nao configurada. Defina PANEL_API_KEY ou config.json.",
        )
    api_key = _extract_api_key(request)
    if not api_key or api_key != settings.api_key:
        raise ApiError(status=401, code="unauthorized", message="API key invalida ou ausente.")
