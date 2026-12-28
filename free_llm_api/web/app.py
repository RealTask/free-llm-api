"""
FastAPI Application

Main FastAPI application for the free LLM API.
"""

from contextlib import asynccontextmanager
import argparse
import logging
import os
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from free_llm_api import FreeLLMAPI, FreeLLMAPIConfig

logger = logging.getLogger(__name__)

# Global API instance
_api: Optional[FreeLLMAPI] = None


def get_api() -> FreeLLMAPI:
    """Get the global API instance."""
    global _api
    if _api is None:
        _api = FreeLLMAPI()
    return _api


async def initialize_api():
    """Initialize the global API instance."""
    api = get_api()
    if not api._initialized:
        await api.initialize()
    return api


def create_app(
    config: Optional[FreeLLMAPIConfig] = None,
    debug: bool = False,
) -> FastAPI:
    """Create and configure the FastAPI application."""
    global _api
    _api = FreeLLMAPI(config or FreeLLMAPIConfig())

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        logger.info("Starting Free LLM API server...")
        await initialize_api()
        yield
        logger.info("Shutting down Free LLM API server...")
        if _api:
            await _api.close()

    app = FastAPI(
        title="Free LLM API",
        description="A comprehensive API for accessing free LLM providers",
        version="2.1.0",
        docs_url="/docs",
        redoc_url="/redoc",
        openapi_url="/openapi.json",
        debug=debug,
        lifespan=lifespan,
    )

    # Restrict CORS origins by default; configure via CORS_ORIGINS (comma-separated).
    origins = [
        origin.strip()
        for origin in os.getenv("CORS_ORIGINS", "http://localhost:8000").split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    from .routes import (
        chat_router,
        providers_router,
        models_router,
        health_router,
        benchmark_router,
        stats_router,
        embed_router,
        image_router,
        advanced_router,
        web_router,
    )

    # Web UI routes (must come before API routes to avoid conflicts)
    app.include_router(web_router)

    # API routes
    app.include_router(chat_router, prefix="/api/v1/chat", tags=["chat"])
    app.include_router(providers_router, prefix="/api/v1/providers", tags=["providers"])
    app.include_router(models_router, prefix="/api/v1/models", tags=["models"])
    app.include_router(health_router, prefix="/api/v1/health", tags=["health"])
    app.include_router(benchmark_router, prefix="/api/v1/benchmark", tags=["benchmark"])
    app.include_router(stats_router, prefix="/api/v1/stats", tags=["stats"])
    app.include_router(embed_router, prefix="/api/v1/embed", tags=["embeddings"])
    app.include_router(image_router, prefix="/api/v1/image", tags=["image"])
    app.include_router(advanced_router, prefix="/api/v1", tags=["advanced"])

    static_path = os.path.join(os.path.dirname(__file__), "static")
    app.mount("/static", StaticFiles(directory=static_path), name="static")

    @app.get("/", summary="Root endpoint")
    async def root():
        return {
            "name": "Free LLM API",
            "version": "2.1.0",
            "description": "A comprehensive API for accessing free LLM providers",
            "docs": "/docs",
        }

    @app.get("/health", summary="Health check")
    async def health_check():
        return {"status": "healthy"}

    @app.exception_handler(Exception)
    async def exception_handler(request: Request, exc: Exception):
        logger.error(f"Error: {exc}", exc_info=True)
        return JSONResponse(
            status_code=500,
            content={"error": "Internal server error", "message": str(exc)},
        )

    return app


def main():
    """Console-script entry point for `llmapi-server`."""
    parser = argparse.ArgumentParser(description="Run the Free LLM API web server")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1)")
    parser.add_argument("--port", type=int, default=8000, help="Port (default: 8000)")
    parser.add_argument("--reload", action="store_true", help="Enable auto-reload for development")
    parser.add_argument("--debug", action="store_true", help="Enable debug mode")
    args = parser.parse_args()

    import uvicorn

    uvicorn.run(
        "free_llm_api.web.app:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
        log_level="debug" if args.debug else "info",
    )


# Create default app instance
app = create_app()


if __name__ == "__main__":
    main()
