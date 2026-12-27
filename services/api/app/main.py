from contextlib import asynccontextmanager
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy import text
from .config import get_settings
from .db import get_engine
from fastapi.responses import JSONResponse
from .ai import AIError, RateLimitError, local_embedder_status, preload_local_embedder
from .routers import auth, cases, contracts, documents, fraud, legal, reports, rights


def create_app() -> FastAPI:
    s = get_settings()

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        preload_local_embedder()
        yield

    app = FastAPI(title="JusticeLens API", version="0.2.0", lifespan=lifespan)
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in s.cors_origins.split(",")],
                       allow_methods=["*"], allow_headers=["*"], expose_headers=["Retry-After"])
    app.include_router(auth.router)
    for r in (documents, contracts, fraud, rights, cases, legal, reports):
        app.include_router(r.router)

    @app.exception_handler(AIError)
    def ai_error(_, e: AIError):
        if isinstance(e, RateLimitError):
            headers = {"Retry-After": str(e.retry_after)} if e.retry_after is not None else None
            return JSONResponse({"detail": str(e)}, status_code=429, headers=headers)
        return JSONResponse({"detail": str(e)}, status_code=503)

    @app.get("/api/health")
    def health():
        with get_engine().connect() as c:
            vector = c.execute(text("SELECT 1 FROM pg_extension WHERE extname='vector'")).scalar() == 1
        return {"status": "ok", "database": True, "pgvector": vector,
                "llm_configured": bool(s.groq_api_key and s.groq_model), "gemini_configured": bool(s.gemini_api_key),
                "local_embeddings": local_embedder_status()}

    return app


app = create_app()
