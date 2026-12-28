"""
API Routes

Route definitions for the FastAPI web server.
"""

import asyncio
import json
import logging
from typing import Any, Dict, List, Optional, Union

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse, HTMLResponse, PlainTextResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, ConfigDict, Field
import os

from free_llm_api import FreeLLMAPI, get_api

logger = logging.getLogger(__name__)

# Setup templates
templates_path = os.path.join(os.path.dirname(__file__), 'templates')
templates = Jinja2Templates(directory=templates_path)


def _ui_icon(name: str, cls: str = ""):
    """Render an inline SVG sprite icon as safe HTML in templates."""
    from markupsafe import Markup
    safe_name = "".join(ch for ch in str(name) if ch.isalnum() or ch == "_")
    safe_cls = f' class="{cls}"' if cls else ""
    return Markup(
        f'<svg{safe_cls} aria-hidden="true"><use href="#i-{safe_name}"></use></svg>'
    )


templates.env.globals["icon"] = _ui_icon


# Models for request/response
class ChatRequest(BaseModel):
    """Request model for chat endpoint."""
    messages: Union[str, List[Dict[str, Any]]]
    model: Optional[str] = None
    provider: Optional[str] = None
    temperature: float = 0.7
    max_tokens: Optional[int] = None
    use_cache: bool = True
    stream: bool = False
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "messages": "What is AI?",
                "model": "llama-3.1-8b-instant",
                "provider": "groq",
                "temperature": 0.7,
                "max_tokens": 100,
                "use_cache": True,
                "stream": False,
            }
        },
    )


class ChatResponse(BaseModel):
    """Response model for chat endpoint."""
    request_id: str
    provider: str
    model: str
    content: str
    latency_ms: float
    success: bool
    cached: bool = False
    error: Optional[str] = None
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "request_id": "req_12345",
                "provider": "groq",
                "model": "llama-3.1-8b-instant",
                "content": "AI stands for Artificial Intelligence...",
                "latency_ms": 123.45,
                "success": True,
                "cached": False,
                "error": None,
            }
        },
    )


class EmbedRequest(BaseModel):
    """Request model for embedding endpoint."""
    text: str
    model: Optional[str] = None
    provider: Optional[str] = None
    use_cache: bool = True
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "text": "Hello world",
                "model": "text-embedding-ada-002",
                "provider": "openrouter",
                "use_cache": True,
            }
        },
    )


class ImageRequest(BaseModel):
    """Request model for image generation endpoint."""
    prompt: str
    model: Optional[str] = None
    provider: Optional[str] = None
    use_cache: bool = True
    
    model_config = ConfigDict(
        json_schema_extra={
            "example": {
                "prompt": "A beautiful sunset over mountains",
                "model": "stable-diffusion-3.5",
                "provider": "stable_diffusion",
                "use_cache": True,
            }
        },
    )


# Get API instance
async def get_api_instance() -> FreeLLMAPI:
    """Dependency to get API instance."""
    api = get_api()
    if not api._initialized:
        await api.initialize()
    return api


# Web UI Routes
web_router = APIRouter()


@web_router.get("/", response_class=HTMLResponse)
async def home_page(request: Request):
    """Home page."""
    return templates.TemplateResponse(request, "home.html", {
        "request": request,
        "active_page": "home"
    })


@web_router.get("/dashboard", response_class=HTMLResponse)
async def dashboard_page(request: Request):
    """Dashboard page."""
    return templates.TemplateResponse(request, "dashboard.html", {
        "request": request,
        "active_page": "dashboard"
    })


@web_router.get("/chat", response_class=HTMLResponse)
async def chat_page(request: Request):
    """Chat page."""
    return templates.TemplateResponse(request, "chat.html", {
        "request": request,
        "active_page": "chat"
    })


@web_router.get("/providers", response_class=HTMLResponse)
async def providers_page(request: Request):
    """Providers page."""
    return templates.TemplateResponse(request, "providers.html", {
        "request": request,
        "active_page": "providers"
    })


@web_router.get("/models", response_class=HTMLResponse)
async def models_page(request: Request):
    """Models page."""
    return templates.TemplateResponse(request, "models.html", {
        "request": request,
        "active_page": "models"
    })


@web_router.get("/health", response_class=HTMLResponse)
async def health_page(request: Request):
    """Health status page."""
    return templates.TemplateResponse(request, "health.html", {
        "request": request,
        "active_page": "health"
    })


@web_router.get("/benchmarks", response_class=HTMLResponse)
async def benchmarks_page(request: Request):
    """Benchmarks page."""
    return templates.TemplateResponse(request, "benchmarks.html", {
        "request": request,
        "active_page": "benchmarks"
    })


@web_router.get("/settings", response_class=HTMLResponse)
async def settings_page(request: Request):
    """Settings page."""
    return templates.TemplateResponse(request, "settings.html", {
        "request": request,
        "active_page": "settings"
    })


# Chat router
chat_router = APIRouter()


@chat_router.post("/", response_model=ChatResponse, summary="Send chat message")
async def chat(
    request: ChatRequest,
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    Send a chat message to an LLM.
    
    This endpoint allows you to send messages to various LLM providers
    with automatic provider selection, load balancing, and caching.
    """
    try:
        result = await api.chat(
            messages=request.messages,
            model=request.model,
            provider=request.provider,
            temperature=request.temperature,
            max_tokens=request.max_tokens,
            use_cache=request.use_cache,
        )
        
        if not result.success:
            raise HTTPException(
                status_code=500,
                detail={"error": result.error or "Chat failed"},
            )
        
        return ChatResponse(
            request_id=result.request_context.request_id,
            provider=result.provider,
            model=result.model,
            content=result.content,
            latency_ms=result.latency_ms,
            success=result.success,
            cached=result.cached,
            error=result.error,
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Chat error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


@chat_router.post("/stream", summary="Stream chat response")
async def chat_stream(
    request: ChatRequest,
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    Stream a chat response from an LLM.
    
    This endpoint returns a streaming response for real-time interaction.
    """
    try:
        # Create streaming generator (auto-selects provider/model with fallback)
        async def generate():
            try:
                async for chunk in api.stream(
                    messages=request.messages,
                    model=request.model,
                    provider=request.provider,
                    temperature=request.temperature,
                    max_tokens=request.max_tokens,
                ):
                    data = json.dumps({
                        "content": chunk.content,
                        "provider": chunk.provider,
                        "model": chunk.model,
                        "chunk_id": chunk.chunk_id,
                        "finish_reason": chunk.finish_reason,
                    })
                    yield f"data: {data}\n\n"

                yield "event: complete\ndata: {}\n\n"
            except Exception as exc:
                error_data = json.dumps({"error": str(exc)})
                yield f"event: error\ndata: {error_data}\n\n"

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
        )

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Stream error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


# Providers router
providers_router = APIRouter()


@providers_router.get("/", summary="List all providers")
async def list_providers(
    category: Optional[str] = Query(None, description="Filter by category"),
    status: Optional[str] = Query(None, description="Filter by status"),
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    List all available providers with optional filtering.
    """
    try:
        from core.models import ProviderCategory, ProviderStatus
        
        category_enum = None
        if category:
            try:
                category_enum = ProviderCategory(category)
            except ValueError:
                pass
        
        status_enum = None
        if status:
            try:
                status_enum = ProviderStatus(status)
            except ValueError:
                pass
        
        providers = api.list_providers(category_enum, status_enum)
        
        # Get details for each provider
        result = []
        for provider in providers:
            info = api.get_provider_info(provider)
            if info:
                result.append({
                    "name": provider,
                    "info": info,
                })
        
        return {"providers": result, "count": len(result)}
        
    except Exception as e:
        logger.error(f"List providers error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


@providers_router.get("/{provider}", summary="Get provider information")
async def get_provider(
    provider: str,
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    Get detailed information about a specific provider.
    """
    try:
        info = api.get_provider_info(provider)
        if not info:
            raise HTTPException(
                status_code=404,
                detail={"error": f"Provider {provider} not found"},
            )
        return info
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Get provider error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


# Models router
models_router = APIRouter()


@models_router.get("/", summary="List all models")
async def list_models(
    provider: Optional[str] = Query(None, description="Filter by provider"),
    category: Optional[str] = Query(None, description="Filter by category"),
    capability: Optional[str] = Query(None, description="Filter by capability"),
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    List all available models with optional filtering.
    """
    try:
        models = api.list_models(provider, category, capability)
        return {"models": models, "count": len(models)}
        
    except Exception as e:
        logger.error(f"List models error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


@models_router.get("/{provider}/{model}", summary="Get model information")
async def get_model(
    provider: str,
    model: str,
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    Get detailed information about a specific model.
    """
    try:
        info = api.get_model_info(provider, model)
        if not info:
            raise HTTPException(
                status_code=404,
                detail={"error": f"Model {model} not found for provider {provider}"},
            )
        return info
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Get model error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


# Health router
health_router = APIRouter()


@health_router.get("/", summary="Get health summary")
async def get_health_summary(
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    Get a summary of health status for all providers.
    """
    try:
        return api.get_health_status()
        
    except Exception as e:
        logger.error(f"Health summary error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


@health_router.get("/{provider}", summary="Get provider health status")
async def get_provider_health(
    provider: str,
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    Get health status for a specific provider.
    """
    try:
        health = api.get_health_status(provider)
        if not health:
            raise HTTPException(
                status_code=404,
                detail={"error": f"Provider {provider} not found"},
            )
        return health
        
    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Provider health error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


# Benchmark router
benchmark_router = APIRouter()


@benchmark_router.post("/", summary="Run benchmark")
async def run_benchmark(
    provider: Optional[str] = Query(None, description="Provider to benchmark"),
    model: Optional[str] = Query(None, description="Model to benchmark"),
    benchmark_type: str = Query("latency", description="Type of benchmark"),
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    Run a benchmark on providers.
    """
    try:
        results = await api.run_benchmark(
            provider=provider,
            model=model,
            benchmark_type=benchmark_type,
        )
        return {"results": results}
        
    except Exception as e:
        logger.error(f"Benchmark error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


# Stats router
stats_router = APIRouter()


@stats_router.get("/", summary="Get API statistics")
async def get_stats(
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    Get API statistics including cache, rate limiting, and provider stats.
    """
    try:
        return api.get_stats()
        
    except Exception as e:
        logger.error(f"Stats error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


# Embedding router
embed_router = APIRouter()


@embed_router.post("/", summary="Generate embeddings")
async def embed(
    request: EmbedRequest,
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    Generate embeddings for text.
    """
    try:
        result = await api.embed(
            text=request.text,
            model=request.model,
            provider=request.provider,
            use_cache=request.use_cache,
        )
        
        if not result.success:
            raise HTTPException(
                status_code=500,
                detail={"error": result.error or "Embedding failed"},
            )
        
        return {
            "provider": result.provider,
            "model": result.model,
            "embedding": result.content,
            "latency_ms": result.latency_ms,
            "success": result.success,
            "cached": result.cached,
        }

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Embedding error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


# Image router
image_router = APIRouter()


@image_router.post("/", summary="Generate image")
async def generate_image(
    request: ImageRequest,
    api: FreeLLMAPI = Depends(get_api_instance),
):
    """
    Generate an image from a text prompt.
    """
    try:
        result = await api.generate_image(
            prompt=request.prompt,
            model=request.model,
            provider=request.provider,
            use_cache=request.use_cache,
        )
        
        if not result.success:
            raise HTTPException(
                status_code=500,
                detail={"error": result.error or "Image generation failed"},
            )
        
        # Return image as bytes
        return JSONResponse(content={
            "provider": result.provider,
            "model": result.model,
            "image": result.content.hex() if isinstance(result.content, bytes) else result.content,
            "latency_ms": result.latency_ms,
            "success": result.success,
            "cached": result.cached,
        })

    except HTTPException:
        raise
    except Exception as e:
        logger.error(f"Image generation error: {e}")
        raise HTTPException(
            status_code=500,
            detail={"error": str(e)},
        )


# ---------------------------------------------------------------------------
# Advanced v2.1 routes: JSON, batch, conversations, metrics, keys, circuits
# ---------------------------------------------------------------------------
advanced_router = APIRouter()


class JsonRequest(BaseModel):
    messages: Union[str, List[Dict[str, Any]]]
    json_schema: Optional[Dict[str, Any]] = Field(default=None, alias="schema")
    max_attempts: int = 3
    provider: Optional[str] = None
    model: Optional[str] = None
    temperature: float = 0.7


class BatchRequest(BaseModel):
    prompts: List[Union[str, List[Dict[str, Any]], Dict[str, Any]]]
    max_concurrency: int = 5
    provider: Optional[str] = None
    model: Optional[str] = None
    embed: bool = False


class ConversationChatRequest(BaseModel):
    message: str
    system_prompt: Optional[str] = None
    provider: Optional[str] = None
    model: Optional[str] = None


@advanced_router.post("/chat/json", summary="Structured JSON chat")
async def chat_json_endpoint(
    request: JsonRequest,
    api: FreeLLMAPI = Depends(get_api_instance),
):
    try:
        result = await api.chat_json(
            request.messages,
            schema=request.json_schema,
            max_attempts=request.max_attempts,
            provider=request.provider,
            model=request.model,
            temperature=request.temperature,
        )
        if not result.valid:
            raise HTTPException(status_code=422, detail={"error": result.error})
        return result.to_dict()
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"JSON chat error: {exc}")
        raise HTTPException(status_code=500, detail={"error": str(exc)})


@advanced_router.post("/batch", summary="Run bounded-concurrency batch requests")
async def batch_endpoint(
    request: BatchRequest,
    api: FreeLLMAPI = Depends(get_api_instance),
):
    try:
        kwargs = {
            "max_concurrency": max(1, min(request.max_concurrency, 50)),
            "provider": request.provider,
            "model": request.model,
        }
        results = await (
            api.batch_embed(request.prompts, **kwargs)
            if request.embed
            else api.batch_chat(request.prompts, **kwargs)
        )
        return {
            "total": len(results),
            "succeeded": sum(1 for r in results if r.success),
            "results": [r.to_dict() for r in results],
        }
    except Exception as exc:
        logger.error(f"Batch error: {exc}")
        raise HTTPException(status_code=500, detail={"error": str(exc)})


@advanced_router.get("/conversations", summary="List conversation sessions")
async def list_conversations(api: FreeLLMAPI = Depends(get_api_instance)):
    return {"sessions": api.conversations.list_sessions()}


@advanced_router.get("/conversations/{session_id}", summary="Get conversation state")
async def get_conversation(session_id: str, api: FreeLLMAPI = Depends(get_api_instance)):
    conv = api.conversation(session_id)
    return conv.to_dict()


@advanced_router.delete("/conversations/{session_id}", summary="Delete conversation")
async def delete_conversation(session_id: str, api: FreeLLMAPI = Depends(get_api_instance)):
    deleted = api.conversations.delete(session_id)
    if not deleted:
        raise HTTPException(status_code=404, detail={"error": "Conversation not found"})
    return {"deleted": session_id}


@advanced_router.post("/conversations/{session_id}/chat", summary="Continue a conversation")
async def conversation_chat(
    session_id: str,
    request: ConversationChatRequest,
    api: FreeLLMAPI = Depends(get_api_instance),
):
    try:
        result = await api.conversations.chat(
            session_id,
            request.message,
            system_prompt=request.system_prompt,
            provider=request.provider,
            model=request.model,
        )
        if not result.success:
            raise HTTPException(status_code=500, detail={"error": result.error})
        return {
            "session_id": session_id,
            "content": result.content,
            "provider": result.provider,
            "model": result.model,
            "latency_ms": result.latency_ms,
            "messages": api.conversation(session_id).as_messages(),
        }
    except HTTPException:
        raise
    except Exception as exc:
        logger.error(f"Conversation error: {exc}")
        raise HTTPException(status_code=500, detail={"error": str(exc)})


@advanced_router.get("/metrics", summary="Get rolling-window telemetry")
async def get_metrics(api: FreeLLMAPI = Depends(get_api_instance)):
    return api.get_metrics()


@advanced_router.get("/metrics/prometheus", response_class=PlainTextResponse, summary="Prometheus metrics")
async def get_prometheus_metrics(api: FreeLLMAPI = Depends(get_api_instance)):
    return PlainTextResponse(api.export_metrics("prometheus"), media_type="text/plain")


@advanced_router.get("/keys", summary="Check configured provider credentials")
async def get_keys(api: FreeLLMAPI = Depends(get_api_instance)):
    status = api.get_key_status()
    return {"configured": sum(status.values()), "total": len(status), "providers": status}


@advanced_router.get("/circuits", summary="Get circuit breaker states")
async def get_circuits(api: FreeLLMAPI = Depends(get_api_instance)):
    return api.circuit_breakers.to_dict()


@advanced_router.post("/circuits/reset", summary="Reset circuit breakers")
async def reset_circuits(provider: Optional[str] = Query(None), api: FreeLLMAPI = Depends(get_api_instance)):
    api.reset_circuits(provider)
    return {"reset": provider or "all", "circuits": api.circuit_breakers.to_dict()}
