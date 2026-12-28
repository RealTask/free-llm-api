"""Regression tests for bug fixes and packaging/entry points."""

import asyncio
import importlib
import pkgutil
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from core.models import ProviderStatus
from core.orchestration import LoadBalancer
from core.provider_registry import get_registry
from free_llm_api import FreeLLMAPI, FreeLLMAPIConfig
from providers.image.flux import FLUXProvider
from providers.llm.google_ai_studio import GoogleAIStudioProvider
from trial_credits.providers_with_credits import get_providers_by_credit_amount


def test_all_modules_import():
    """Every package module must import without NameError or missing dependencies."""
    for name in [
        "cli", "config", "core", "examples", "free_llm_api", "middleware",
        "providers", "services", "trial_credits", "utils", "web",
    ]:
        pkg = importlib.import_module(name)
        for module_info in pkgutil.walk_packages(pkg.__path__, pkg.__name__ + "."):
            assert importlib.import_module(module_info.name) is not None


def test_console_entry_points_are_callable():
    """Both console scripts must resolve to synchronous callables."""
    cli_main = importlib.import_module("cli.main")
    web_app = importlib.import_module("free_llm_api.web.app")
    assert callable(cli_main.main) and not asyncio.iscoroutinefunction(cli_main.main)
    assert callable(web_app.main) and not asyncio.iscoroutinefunction(web_app.main)


def test_legacy_web_shims():
    """The legacy top-level web package still re-exports the canonical app."""
    from free_llm_api.web.app import app as canonical_app
    from free_llm_api.web import create_app as canonical_create_app
    from web import create_app as legacy_create_app
    from web.app import app as legacy_app
    from web.routes import chat_router as legacy_chat_router
    assert legacy_app is canonical_app
    assert legacy_create_app is canonical_create_app
    assert legacy_chat_router is not None


def test_get_stats_includes_load_balancer():
    """FreeLLMAPI.get_stats used to crash with AttributeError on LoadBalancer.stats."""
    api = FreeLLMAPI(FreeLLMAPIConfig(enable_health_monitoring=False))

    async def run():
        await api.initialize()
        stats = api.get_stats()
        assert stats["orchestrator"]["load_balancer"]["strategy"] == "round_robin"
        await api.close()

    asyncio.run(run())


def test_load_balancer_stats_property():
    lb = LoadBalancer()
    assert lb.stats["provider_stats"] == {}
    assert lb.stats["request_counts"] == {}


def test_registry_update_status_uses_datetime():
    """ProviderRegistry.update_status used to raise NameError: datetime."""
    registry = get_registry()

    async def run():
        await registry.initialize()
        name = next(iter(registry.list_providers()))
        registry.update_status(name, ProviderStatus.AVAILABLE, response_time=0.1)
        assert registry.get_metadata(name).status == ProviderStatus.AVAILABLE
        await registry.cleanup()

    asyncio.run(run())


def test_trial_credit_filter_does_not_crash():
    """get_providers_by_credit_amount used to raise NameError: logger."""
    assert isinstance(get_providers_by_credit_amount(min_credits=0), list)


def test_non_llm_providers_are_instantiable():
    """Non-LLM providers were abstract because BaseProvider required chat/complete."""
    provider = FLUXProvider()
    assert provider.config.category.value == "image"
    with pytest.raises(NotImplementedError):
        asyncio.run(provider.chat("flux", "hello"))


def test_google_ai_studio_request_format():
    """Google generateContent requires x-goog-api-key and parts-based contents."""
    provider = GoogleAIStudioProvider(api_key="test-key")
    headers = provider._get_headers()
    assert headers["x-goog-api-key"] == "test-key"
    assert "x-api-key" not in headers

    with patch("httpx.AsyncClient") as mock_client:
        mock_response = MagicMock()
        mock_response.status_code = 200
        mock_response.json.return_value = {
            "candidates": [{"content": {"parts": [{"text": "Hi"}]}}]
        }
        post = mock_client.return_value.__aenter__.return_value.post
        post.return_value = mock_response

        result = asyncio.run(
            provider.chat(
                "gemma-3-27b-instruct",
                [
                    {"role": "system", "content": "Be brief"},
                    {"role": "user", "content": "Hello"},
                    {"role": "assistant", "content": "Hi"},
                ],
            )
        )
        assert result == "Hi"
        payload = post.call_args.kwargs["json"]
        assert payload["contents"] == [
            {"role": "user", "parts": [{"text": "Hello"}]},
            {"role": "model", "parts": [{"text": "Hi"}]},
        ]
        assert payload["systemInstruction"] == {"parts": [{"text": "Be brief"}]}


def test_web_app_endpoints_and_error_codes():
    """The FastAPI app must serve UI, API, docs, and proper 404s."""
    from free_llm_api.web.app import app

    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert client.get("/health").status_code == 200
        assert client.get("/docs").status_code == 200
        assert client.get("/api/v1/providers/").status_code == 200
        resp = client.get("/api/v1/providers/does-not-exist")
        assert resp.status_code == 404
        assert client.get("/api/v1/stats/").status_code == 200
