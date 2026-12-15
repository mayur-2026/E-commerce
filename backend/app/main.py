from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1.mcp import router as mcp_router
from app.api.v1.router import api_router
from app.core.config import get_settings


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        description=(
            "Agent-Ready E-commerce Backend for testing Zivva AI's autonomous shopping "
            "capabilities with scoped API keys, spending limits, idempotency protection, "
            "and backend-owned Stripe Test Mode checkout."
        ),
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(api_router, prefix=settings.API_V1_PREFIX)
    app.include_router(mcp_router)

    @app.get("/", tags=["root"])
    def root() -> dict[str, str]:
        return {
            "service": settings.APP_NAME,
            "docs": "/docs",
            "health": f"{settings.API_V1_PREFIX}/health",
        }

    @app.get("/openapi.json", include_in_schema=False)
    def root_openapi() -> JSONResponse:
        return JSONResponse(content=app.openapi())

    @app.get("/.well-known/zivva.json", include_in_schema=False)
    def zivva_well_known() -> JSONResponse:
        return JSONResponse(
            content={
                "site_id": "site_yiYj6y7cxDQIOpt_",
                "verification": "zvc_D2viHEgOCwLPb1jSz8u50W62Q9ATOrPp",
                "openapi": "https://e-commerce-6clj.onrender.com:443/openapi.json",
                "mcp": "/mcp",
            },
            headers={"Cache-Control": "no-store"},
        )

    return app


app = create_app()
