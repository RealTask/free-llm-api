# Free LLM API

A unified, async Python library, CLI, and FastAPI server for **24 free-tier AI providers** (181 models) across chat, embeddings, images, and speech.

## Features

- **Smart routing & resilience**: category-aware provider/model ranking, circuit breakers, automatic multi-provider fallback, and accurate response attribution.
- **Rich APIs**: async chat, streaming, embeddings, image generation, structured JSON with schema validation, bounded-concurrency batching, and stateful conversations.
- **Observability**: rolling-window telemetry (p50/p95/p99 latency, tokens, errors) with Prometheus export, health checks, and benchmarking.
- **Caching & rate limiting**: response/embedding/image caching plus per-provider rate limiting and retries.
- **Interfaces**: `llmapi` CLI and `llmapi-server` FastAPI app with a web UI and OpenAPI docs.

## Install

```bash
pip install -r requirements.txt
pip install -e .          # or: pip install -e ".[dev]" for tests
```

Python 3.9+. Set only the keys you need (see `llmapi keys`):

```bash
export GROQ_API_KEY="..."
export GOOGLE_AI_STUDIO_API_KEY="..."
export OPENROUTER_API_KEY="..."
```

## Quick start

```python
import asyncio
from free_llm_api import FreeLLMAPI

async def main():
    async with FreeLLMAPI() as api:
        # Automatic provider selection with circuit breaking and fallback
        result = await api.chat("Explain async/await in one sentence.")
        print(result.content, result.provider, result.model, result.attempts)

        # Structured JSON with schema validation and self-correction
        data = await api.chat_json(
            "Return the capital and population of France as JSON.",
            schema={
                "type": "object",
                "required": ["capital", "population"],
                "properties": {"capital": {"type": "string"}, "population": {"type": "integer"}},
            },
        )
        print(data.data if data.valid else data.error)

        # Multi-turn conversation
        await api.conversations.chat("demo", "Hi, I'm learning Python.")
        reply = await api.conversations.chat("demo", "What should I practice next?")
        print(reply.content)

        # Concurrent batch (ordered results, bounded parallelism)
        results = await api.batch_chat(["Name a color", "Name a fruit"], max_concurrency=2)
        print([r.result.content for r in results if r.success])

        # Streaming with automatic fallback
        async for chunk in api.stream("Tell me a short story"):
            print(chunk.content, end="", flush=True)

asyncio.run(main())
```

Also available: `await api.embed(text, ...)`, `await api.generate_image(prompt, ...)`, `api.get_metrics()`, `api.export_metrics("prometheus")`, `api.get_key_status()`, and `api.reset_circuits()`.

## CLI

```bash
llmapi keys                       # configured vs missing API keys
llmapi chat "What is AI?" --provider groq
llmapi json "List 3 colors as JSON" --schema schema.json
llmapi batch "Say hi" "Say bye" --concurrency 2
llmapi conversation demo --system "You are concise"
llmapi metrics [json|prometheus]
llmapi circuits [--reset]
llmapi list                       # providers
llmapi health
llmapi --interactive
```

## Web server

```bash
llmapi-server --host 127.0.0.1 --port 8000
```

- Web UI: `http://127.0.0.1:8000/` · OpenAPI docs: `http://127.0.0.1:8000/docs`
- Console: dark/light theme, command palette (`⌘K`), live telemetry dashboard, streaming chat with local sessions, provider/model catalog, benchmarks, health & circuit controls, and key status.
- Core: `/api/v1/chat`, `/api/v1/chat/stream`, `/api/v1/embed`, `/api/v1/image`, `/api/v1/providers`, `/api/v1/models`, `/api/v1/health`, `/api/v1/benchmark`, `/api/v1/stats`
- Advanced: `/api/v1/chat/json`, `/api/v1/batch`, `/api/v1/conversations`, `/api/v1/metrics`, `/api/v1/metrics/prometheus`, `/api/v1/keys`, `/api/v1/circuits`

Set `CORS_ORIGINS` (comma-separated) to allow extra browser origins.

## Tests

```bash
pytest -q
```

## Project layout

| Path | Purpose |
| --- | --- |
| `free_llm_api/` | Public `FreeLLMAPI` and FastAPI app/routes |
| `core/` | Registry, smart router, orchestration, conversations, batch, structured JSON, prompts, streaming, caching |
| `middleware/` | Circuit breakers, rate limiting, retries |
| `services/` | Health monitor, benchmark runner, telemetry |
| `providers/` | LLM, image, speech, and embedding providers |
| `cli/`, `web/` | CLI commands and legacy `web` compatibility shim |
| `tests/` | Unit and regression tests |

Free-tier limits and API keys are set by each provider and can change; check the provider's docs before relying on a quota.

## License

MIT — see [LICENSE](LICENSE).
