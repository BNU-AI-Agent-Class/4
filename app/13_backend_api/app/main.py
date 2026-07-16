"""FastAPI entrypoint for Qiming Agent Core."""

try:
    from fastapi import FastAPI, Request
except Exception:  # pragma: no cover - allows early skeleton import without deps installed
    FastAPI = None  # type: ignore


if FastAPI is not None:
    app = FastAPI(title="Qiming Agent Core", version="0.1.0")

    from app.routes import admin, auth, chat, compat, heartbeat, prompt_patch, tool_status
    from qiming_core.config.settings import load_settings

    app.include_router(auth.router)
    app.include_router(chat.router)
    app.include_router(compat.router)
    app.include_router(heartbeat.router)
    app.include_router(prompt_patch.router)
    app.include_router(tool_status.router)
    app.include_router(admin.router)

    if load_settings().debug_routes_enabled:
        from app.routes import debug

        app.include_router(debug.router)

    @app.middleware("http")
    async def prevent_api_response_caching(request: Request, call_next):
        response = await call_next(request)
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store, private"
            response.headers["Pragma"] = "no-cache"
        return response

    @app.get("/api/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}
else:
    app = None
