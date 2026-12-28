"""Tests for the advanced v2.1 capabilities."""

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from core.models import (
    ModelMetadata,
    ProviderCategory,
    ProviderMetadata,
    ProviderStatus,
)
from core.smart_router import SmartRouter, has_credentials
from core.conversation import Conversation, ConversationManager
from core.batch import batch_chat, batch_embed
from core.structured import chat_json, parse_json, validate_schema
from core.prompts import PromptTemplate, few_shot_messages
from middleware.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitBreakerRegistry,
    CircuitState,
    is_retryable_error,
)
from services.telemetry import Telemetry, percentile
from free_llm_api import FreeLLMAPI, FreeLLMAPIConfig


class FakeProvider:
    """Minimal provider stub with configurable async behaviours."""

    def __init__(
        self,
        name,
        category="llm",
        *,
        chat_impl=None,
        embed_impl=None,
        generate_impl=None,
        stream_impl=None,
    ):
        self.name = name
        self.config = SimpleNamespace(name=name, category=ProviderCategory(category))
        self.chat_calls = []
        self.embed_calls = []
        self.generate_calls = []
        self._chat = chat_impl
        self._embed = embed_impl
        self._generate = generate_impl
        self._stream = stream_impl

    async def chat(self, model, messages, **kwargs):
        self.chat_calls.append((model, messages, kwargs))
        if self._chat:
            return await self._chat(model, messages, **kwargs) if asyncio.iscoroutinefunction(self._chat) else self._chat(model, messages, **kwargs)
        return f"{self.name}:{model}:ok"

    async def embed(self, model, text, **kwargs):
        self.embed_calls.append((model, text, kwargs))
        if self._embed:
            return await self._embed(model, text, **kwargs) if asyncio.iscoroutinefunction(self._embed) else self._embed(model, text, **kwargs)
        return [0.1, 0.2, 0.3]

    async def generate(self, prompt, model=None, **kwargs):
        self.generate_calls.append((prompt, model, kwargs))
        if self._generate:
            return await self._generate(prompt, model, **kwargs) if asyncio.iscoroutinefunction(self._generate) else self._generate(prompt, model, **kwargs)
        return b"PNG"

    async def stream_chat(self, model, messages, **kwargs):
        if self._stream:
            async for chunk in self._stream(model, messages, **kwargs):
                yield chunk
        else:
            yield {"content": f"{self.name}:chunk", "finish_reason": "stop"}


class FakeRegistry:
    """In-memory registry with provider instances and metadata."""

    def __init__(self, providers):
        self.providers = providers
        self._metadata = {}
        self._initialized = True
        for name, provider in providers.items():
            cat = provider.config.category
            self._metadata[name] = ProviderMetadata(
                name=name,
                category=cat,
                requires_auth=False,
                models=[ModelMetadata(id=f"{name}-model", name=f"{name}-model")],
                status=ProviderStatus.AVAILABLE,
            )

    def get_metadata(self, name):
        return self._metadata.get(name)

    def get_provider(self, name, **kwargs):
        return self.providers.get(name)

    def list_providers(self, category=None, status=None):
        return [
            name
            for name, meta in self._metadata.items()
            if (category is None or meta.category == category)
            and (status is None or meta.status == status)
        ]

    def get_best_provider(self, *args, **kwargs):
        first = next(iter(self._metadata), None)
        return {"name": first} if first else None

    async def initialize(self):
        self._initialized = True

    async def cleanup(self):
        pass


def make_api(providers, **config_kwargs):
    """Create a FreeLLMAPI bound to a fake registry."""
    options = {"enable_health_monitoring": False, "enable_caching": False}
    options.update(config_kwargs)
    api = FreeLLMAPI(FreeLLMAPIConfig(**options))
    registry = FakeRegistry(providers)
    api.registry = registry
    api.orchestrator.registry = registry
    api.orchestrator.load_balancer.registry = registry
    api.orchestrator.fallback_manager.registry = registry
    api.orchestrator.routing_strategy.registry = registry
    api.orchestrator.smart_router.registry = registry
    api.smart_router.registry = registry
    api._initialized = True
    return api


# ---------------------------------------------------------------------------
# Circuit breaker
# ---------------------------------------------------------------------------


def test_error_classification():
    assert is_retryable_error(asyncio.TimeoutError())
    assert is_retryable_error(RuntimeError("429 Too Many Requests"))
    assert is_retryable_error(ConnectionError("connection reset"))
    assert not is_retryable_error(ValueError("Invalid API key"))
    assert not is_retryable_error(PermissionError("Unauthorized"))
    assert not is_retryable_error(ValueError("Bad request: invalid model"))


def test_circuit_breaker_transitions():
    config = CircuitBreakerConfig(failure_threshold=2, recovery_timeout=0.01, success_threshold=2)
    breaker = CircuitBreaker("groq", config)
    assert breaker.state == CircuitState.CLOSED
    assert breaker.can_execute()

    breaker.record_failure(RuntimeError("503 Service Unavailable"))
    assert breaker.state == CircuitState.CLOSED
    breaker.record_failure(RuntimeError("503 Service Unavailable"))
    assert breaker.state == CircuitState.OPEN
    assert not breaker.can_execute()

    # Non-retryable errors do not open or add failure counts
    breaker.reset()
    breaker.record_failure(ValueError("Invalid API key"))
    assert breaker.failures == 0
    assert breaker.state == CircuitState.CLOSED

    # Recovery timeout -> half-open -> closed after successes
    breaker.record_failure(RuntimeError("timeout"))
    breaker.record_failure(RuntimeError("timeout"))
    import time

    time.sleep(0.02)
    assert breaker.can_execute()
    assert breaker.state == CircuitState.HALF_OPEN
    breaker.record_success()
    assert breaker.state == CircuitState.HALF_OPEN
    breaker.record_success()
    assert breaker.state == CircuitState.CLOSED


def test_circuit_breaker_registry():
    registry = CircuitBreakerRegistry(CircuitBreakerConfig(failure_threshold=1))
    assert registry.is_available("groq")
    registry.record_failure("groq", RuntimeError("timeout"))
    assert not registry.is_available("groq")
    assert "open" in registry.to_dict()["groq"]["state"]
    registry.reset("groq")
    assert registry.is_available("groq")


# ---------------------------------------------------------------------------
# Unified enums & smart router
# ---------------------------------------------------------------------------


def test_provider_category_enum_is_unified():
    from providers.base_provider import ProviderCategory as BaseCategory

    assert BaseCategory is ProviderCategory
    assert ProviderCategory("llm") == ProviderCategory.LLM


def test_smart_router_prefers_authenticated_and_excludes_open_circuits(monkeypatch):
    registry = FakeRegistry(
        {
            "nokey": FakeProvider("nokey"),
            "withkey": FakeProvider("withkey"),
            "imagep": FakeProvider("imagep", "image"),
        }
    )
    meta = registry.get_metadata("withkey")
    meta.api_key_env_var = "TEST_SMART_ROUTER_KEY"
    monkeypatch.setenv("TEST_SMART_ROUTER_KEY", "secret")
    monkeypatch.delenv("NONEXISTENT_KEY_VAR", raising=False)
    meta.requires_auth = True
    registry.get_metadata("nokey").api_key_env_var = "NONEXISTENT_KEY_VAR"
    registry.get_metadata("nokey").requires_auth = True

    circuits = CircuitBreakerRegistry(CircuitBreakerConfig(failure_threshold=1))
    router = SmartRouter(registry, circuits)
    ranked = router.rank_providers(ProviderCategory.LLM)
    assert ranked[0][0] == "withkey"
    assert "imagep" not in [n for n, _ in ranked]

    circuits.record_failure("withkey", RuntimeError("timeout"))
    assert "withkey" not in [n for n, _ in router.rank_providers(ProviderCategory.LLM)]
    assert has_credentials(meta)


# ---------------------------------------------------------------------------
# Orchestration: fallback & category-aware routing
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_chat_fallback_and_attribution():
    failing = FakeProvider(
        "p1",
        chat_impl=lambda m, msgs, **kw: (_ for _ in ()).throw(RuntimeError("503 overloaded")),
    )
    working = FakeProvider("p2", chat_impl=lambda m, msgs, **kw: "hello from p2")
    api = make_api(
        {"p1": failing, "p2": working},
        circuit_breaker_config=CircuitBreakerConfig(failure_threshold=1),
    )

    result = await api.chat("Hi")
    assert result.success
    assert result.content == "hello from p2"
    assert result.provider == "p2"
    assert result.attempts == ["p1", "p2"]
    assert api.circuit_breakers.to_dict()["p1"]["state"] == "open"
    assert api.get_metrics()["requests"] == 1
    assert api.get_metrics()["by_provider"]["p2"]["requests"] == 1


@pytest.mark.asyncio
async def test_embed_uses_embeddings_category():
    llm = FakeProvider("myllem")
    embedder = FakeProvider("myembedder", "embeddings")
    api = make_api({"myllem": llm, "myembedder": embedder})

    result = await api.embed("hello world")
    assert result.success
    assert result.provider == "myembedder"
    assert result.content == [0.1, 0.2, 0.3]
    assert embedder.embed_calls[0][1] == "hello world"
    assert llm.chat_calls == []


@pytest.mark.asyncio
async def test_image_generation_uses_image_category_and_model():
    image = FakeProvider("myimage", "image")
    api = make_api({"myimage": image})

    result = await api.generate_image("a cat", provider="myimage", model="cat-v1")
    assert result.success
    assert result.provider == "myimage"
    assert result.content == b"PNG"
    assert image.generate_calls[0][0] == "a cat"
    assert image.generate_calls[0][1] == "cat-v1"


@pytest.mark.asyncio
async def test_stream_auto_selects_and_falls_back():
    async def boom(model, messages, **kwargs):
        raise RuntimeError("503 overloaded")
        yield  # pragma: no cover

    failing = FakeProvider("p1", stream_impl=boom)
    working = FakeProvider("p2", stream_impl=lambda m, msgs, **kw: _chunks(["A", "B"]))
    api = make_api({"p1": failing, "p2": working})

    chunks = [c async for c in api.stream("Hi")]
    assert "".join(c.content for c in chunks) == "AB"
    assert all(c.provider == "p2" for c in chunks)


async def _chunks(parts):
    for part in parts:
        yield {"content": part, "finish_reason": None}


# ---------------------------------------------------------------------------
# Conversation, batch, structured JSON, telemetry, prompts
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_conversation_memory_trim_and_persistence(tmp_path):
    api = make_api({"p1": FakeProvider("p1", chat_impl=lambda m, msgs, **kw: f"reply {len(msgs)}")})
    api.config.persist_dir = str(tmp_path)
    api.conversations.persist_dir = str(tmp_path)

    result = await api.conversations.chat("s1", "Hello", system_prompt="Be brief")
    assert result.success
    conv = api.conversation("s1")
    assert len(conv.as_messages()) == 3  # system + user + assistant
    assert conv.as_messages()[0]["role"] == "system"

    assert (tmp_path / "s1.json").exists()
    reloaded = Conversation.load("s1", str(tmp_path))
    assert reloaded is not None and len(reloaded.messages) == 2

    small = Conversation("small", max_messages=4)
    for i in range(10):
        small.add_user(f"u{i}")
    assert len(small.messages) == 4
    assert small.messages[-1].content == "u9"

    assert api.conversations.delete("s1")
    assert not (tmp_path / "s1.json").exists()


@pytest.mark.asyncio
async def test_batch_chat_order_concurrency_and_errors():
    active = 0
    peak = 0

    async def impl(model, messages, **kwargs):
        nonlocal active, peak
        active += 1
        peak = max(peak, active)
        await asyncio.sleep(0.01)
        active -= 1
        if "bad" in str(messages):
            raise RuntimeError("provider error")
        return str(messages).upper()

    api = make_api({"p1": FakeProvider("p1", chat_impl=impl)})
    progress = []
    results = await api.batch_chat(
        ["one", "bad", "three", "four"],
        max_concurrency=2,
        progress_callback=lambda done, total: progress.append((done, total)),
    )
    assert [r.index for r in results] == [0, 1, 2, 3]
    assert [r.success for r in results] == [True, False, True, True]
    assert results[0].result.content == "ONE"
    assert "provider error" in results[1].error
    assert peak <= 2
    assert progress[-1] == (4, 4)


@pytest.mark.asyncio
async def test_batch_embed():
    api = make_api({"e": FakeProvider("e", "embeddings")})
    results = await api.batch_embed(["a", "b"], max_concurrency=2)
    assert len(results) == 2
    assert all(r.success and r.result.content == [0.1, 0.2, 0.3] for r in results)


def test_parse_json_and_validate_schema():
    assert parse_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert parse_json('Here: {"a": 1} thanks') == {"a": 1}
    assert parse_json("[1, 2, 3]") == [1, 2, 3]
    with pytest.raises(ValueError):
        parse_json("no json here")

    schema = {
        "type": "object",
        "required": ["name", "age"],
        "properties": {
            "name": {"type": "string", "minLength": 2},
            "age": {"type": "integer", "minimum": 0},
            "role": {"enum": ["admin", "user"]},
            "tags": {"type": "array", "items": {"type": "string"}},
        },
    }
    assert validate_schema({"name": "Ada", "age": 36, "role": "admin"}, schema) == []
    errors = validate_schema({"name": "A", "age": -1, "role": "guest"}, schema)
    assert len(errors) >= 3


@pytest.mark.asyncio
async def test_chat_json_self_corrects():
    outputs = iter(["Here is JSON:\n```json\n{\"x\": \"bad\"}\n```", '{"x": 42}'])

    async def impl(model, messages, **kwargs):
        return next(outputs)

    api = make_api({"p1": FakeProvider("p1", chat_impl=impl)})
    result = await api.chat_json(
        "Return x",
        schema={"type": "object", "required": ["x"], "properties": {"x": {"type": "integer"}}},
    )
    assert result.valid
    assert result.data == {"x": 42}
    assert result.attempts == 2


@pytest.mark.asyncio
async def test_chat_json_failure():
    api = make_api({"p1": FakeProvider("p1", chat_impl=lambda m, msgs, **kw: "not json")})
    result = await api.chat_json("Return x", max_attempts=2)
    assert not result.valid
    assert result.attempts == 2
    assert result.error


def test_telemetry_percentiles_and_prometheus():
    assert percentile([10, 20, 30, 40], 50) == 25
    telemetry = Telemetry(window_size=10)
    telemetry.record("groq", "m1", 100, True, tokens_input=10, tokens_output=5)
    telemetry.record("groq", "m1", 300, False, error=RuntimeError("timeout"))
    telemetry.record("mistral", "m2", 200, True, cached=True)
    summary = telemetry.summary()
    assert summary["requests"] == 3
    assert summary["success_rate"] == pytest.approx(2 / 3)
    assert summary["latency_ms"]["p95"] == 290
    assert summary["tokens"]["total"] == 15
    assert summary["errors"]["RuntimeError"] == 1
    assert "free_llm_api_requests_total 3" in telemetry.prometheus()
    telemetry.reset()
    assert telemetry.summary()["requests"] == 0


def test_prompt_templates():
    tpl = PromptTemplate("Summarize {topic} in {n} words", system="You are a {role}")
    messages = tpl.render_messages(topic="AI", n=5, role="editor")
    assert messages == [
        {"role": "system", "content": "You are a editor"},
        {"role": "user", "content": "Summarize AI in 5 words"},
    ]
    few = few_shot_messages([{"input": "hi", "output": "hello"}], "bye")
    assert len(few) == 3 and few[-1]["content"] == "bye"


# ---------------------------------------------------------------------------
# CLI and web integration
# ---------------------------------------------------------------------------


def test_cli_advanced_commands_registered():
    from cli.commands import COMMANDS

    for name in ("json", "batch", "conversation", "metrics", "keys", "circuits"):
        assert name in COMMANDS


@pytest.mark.asyncio
async def test_cli_keys_and_metrics_commands(capsys):
    from cli.advanced import KeysCommand, MetricsCommand, CircuitsCommand

    api = make_api({"p1": FakeProvider("p1")})
    result = await KeysCommand(api).execute([])
    assert result.success
    assert "Configured" in capsys.readouterr().out

    result = await MetricsCommand(api).execute(["json"])
    assert result.success
    assert "requests" in capsys.readouterr().out

    result = await CircuitsCommand(api).execute([])
    assert result.success


def test_web_advanced_endpoints():
    from fastapi.testclient import TestClient
    from free_llm_api.web.app import create_app
    from free_llm_api.web import routes

    api = make_api({"p1": FakeProvider("p1", chat_impl=lambda m, msgs, **kw: '{"ok": true}')})
    app = create_app(FreeLLMAPIConfig(enable_health_monitoring=False))
    original = routes.get_api_instance

    async def override():
        return api

    app.dependency_overrides[original] = override

    with TestClient(app) as client:
        assert client.get("/api/v1/keys").status_code == 200
        assert client.get("/api/v1/metrics").status_code == 200
        assert "free_llm_api_requests_total" in client.get("/api/v1/metrics/prometheus").text
        assert client.get("/api/v1/circuits").status_code == 200
        assert client.post("/api/v1/circuits/reset").status_code == 200

        r = client.post("/api/v1/chat/json", json={"messages": "Return ok"})
        assert r.status_code == 200
        assert r.json()["data"] == {"ok": True}

        r = client.post("/api/v1/batch", json={"prompts": ["a", "b"], "max_concurrency": 2})
        assert r.status_code == 200
        assert r.json()["succeeded"] == 2

        assert client.get("/api/v1/conversations").status_code == 200
        r = client.post("/api/v1/conversations/s1/chat", json={"message": "Hello"})
        assert r.status_code == 200
        assert len(r.json()["messages"]) == 2
        assert client.delete("/api/v1/conversations/s1").status_code == 200
