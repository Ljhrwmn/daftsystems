import logging
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from panel_api import __version__
from panel_api.config import settings
from panel_api.core.errors import ApiError
from panel_api.core.loader import load_modules
from panel_api.core.logging import setup_logging
from panel_api.core.request_id import RequestIdMiddleware
from panel_api.core.response import error, ok


def _request_id(request: Request) -> Optional[str]:
    return getattr(request.state, "request_id", None)


def create_app() -> FastAPI:
    setup_logging(settings.log_level)
    app = FastAPI(title="panel-api", version=__version__)
    app.add_middleware(RequestIdMiddleware, header_name=settings.request_id_header)

    if settings.cors_origins:
        app.add_middleware(
            CORSMiddleware,
            allow_origins=settings.cors_origins,
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )

    @app.exception_handler(ApiError)
    async def handle_api_error(request: Request, exc: ApiError) -> JSONResponse:
        return error(
            status=exc.status,
            code=exc.code,
            message=exc.message,
            details=exc.details,
            request_id=_request_id(request),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
        return error(
            status=422,
            code="validation_error",
            message="Requisicao invalida.",
            details=exc.errors(),
            request_id=_request_id(request),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected(request: Request, exc: Exception) -> JSONResponse:
        logging.exception("Erro inesperado")
        return error(
            status=500,
            code="internal_error",
            message="Erro interno.",
            request_id=_request_id(request),
        )

    @app.get("/health")
    async def health(request: Request):
        return ok({"status": "ok"}, request_id=_request_id(request))

    @app.get("/meta")
    async def meta(request: Request):
        return ok(
            {
                "service": "panel-api",
                "version": __version__,
                "modules": getattr(app.state, "module_ids", []),
            },
            request_id=_request_id(request),
        )

    modules = load_modules(strict=settings.strict_modules)
    module_ids = []
    for module in modules:
        app.include_router(module.router)
        module_ids.append(module.name)
    app.state.module_ids = module_ids

    if not settings.api_key and not settings.allow_anonymous:
        logging.warning("PANEL_API_KEY nao configurada. API vai rejeitar requisicoes.")

    return app


app = create_app()
