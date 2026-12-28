# Free LLM API

A unified, async Python library, CLI, and FastAPI server for **24 free-tier AI providers** (181 models) across LLMs, embeddings, image generation, and speech.

## Features

- **One interface** for Groq, Google AI Studio, OpenRouter, Mistral, Cerebras, Cohere, Cloudflare, Hugging Face, NVIDIA, Vercel, GitHub Models, and more.
- **Async chat & streaming** with automatic provider selection, load balancing, and fallback.
- **Caching, rate limiting, retries, health checks, and benchmarking** built in.
- **CLI (`llmapi`)** and **FastAPI server (`llmapi-server`)** with a web UI and OpenAPI docs.

## Install

```bash
pip install -r requirements.txt
pip install -e .          # or: pip install -e ".[dev]" for tests
```

Python 3.9+ is required. Set only the API keys for providers you plan to use:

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
        # Automatic provider selection
        result = await api.chat("Explain async/await in one sentence.")
        print(result.content, result.provider, result.model)

        # Pick a specific provider and model
        result = await api.chat(
            "Write a haiku about Python",
            provider="groq",
            model="llama-3.1-8b-instant",
        )
        print(result.content)

        # Stream chunks
        async for chunk in api.stream("Tell me a short story"):
            print(chunk.content, end="", flush=True)

        # Discover providers and models
        print(api.list_providers())
        print(api.list_models(provider="groq"))

asyncio.run(main())
```

Embeddings and images use `await api.embed(text, ...)` and `await api.generate_image(prompt, ...)`.

## CLI

```bash
llmapi --help
llmapi list                       # providers
llmapi list models groq           # models for a provider
llmapi chat "What is AI?" --provider groq
llmapi health
llmapi stats
llmapi --interactive
```

## Web server

```bash
llmapi-server --host 127.0.0.1 --port 8000
```

- Web UI: `http://127.0.0.1:8000/`
- OpenAPI docs: `http://127.0.0.1:8000/docs`
- API endpoints: `/api/v1/chat`, `/api/v1/embed`, `/api/v1/image`, `/api/v1/providers`, `/api/v1/models`, `/api/v1/health`, `/api/v1/benchmark`, `/api/v1/stats`

Configure allowed CORS origins with `CORS_ORIGINS` (comma-separated, defaults to `http://localhost:8000`).

## Tests

```bash
pytest -q
```

## Project layout

| Path | Purpose |
| --- | --- |
| `free_llm_api/` | Public package: `FreeLLMAPI` and FastAPI app/routes |
| `core/` | Registry, orchestration, streaming, caching, models |
| `providers/` | LLM, image, speech, and embedding provider implementations |
| `middleware/` | Rate limiting and retry logic |
| `services/` | Health monitor and benchmark runner |
| `cli/`, `web/` | CLI commands and legacy `web` compatibility shim |
| `tests/` | Unit and regression tests |

Free-tier limits and API keys are set by each provider and can change; check the provider's docs before relying on a quota.

## License

MIT — see [LICENSE](LICENSE).
