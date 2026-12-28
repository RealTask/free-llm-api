"""
Smart Router

Scores and ranks providers by category, authentication, health, latency,
success rate, circuit state, and required model capabilities.
"""

import logging
import os
from typing import Any, Dict, List, Optional, Tuple

from .models import ProviderCategory, ProviderMetadata, ProviderStatus
from .provider_registry import ProviderRegistry, get_registry
from middleware.circuit_breaker import CircuitBreakerRegistry

logger = logging.getLogger(__name__)

CATEGORY_METHODS = {
    "llm": "chat",
    "multimodal": "chat",
    "embeddings": "embed",
    "image": "generate",
    "speech": "synthesize",
}


def has_credentials(metadata: ProviderMetadata) -> bool:
    """Return True if the provider's API key environment variable is set."""
    if not metadata.requires_auth:
        return True
    env_var = metadata.api_key_env_var
    if not env_var:
        return True
    value = os.getenv(env_var)
    if value and value.strip():
        return True
    # Some providers require an account id alongside the key.
    required = {
        "CLOUDFLARE_API_KEY": "CLOUDFLARE_ACCOUNT_ID",
        "HUGGINGFACE_API_KEY": None,
    }
    extra = required.get(env_var)
    return bool(extra and os.getenv(extra))


class SmartRouter:
    """Rank provider/model candidates for a given operation."""

    def __init__(
        self,
        registry: Optional[ProviderRegistry] = None,
        circuit_breakers: Optional[CircuitBreakerRegistry] = None,
    ):
        self.registry = registry or get_registry()
        self.circuit_breakers = circuit_breakers or CircuitBreakerRegistry()

    def select_model(
        self,
        metadata: ProviderMetadata,
        preferred_model: Optional[str] = None,
        required_capability: Optional[str] = None,
    ) -> Optional[str]:
        """Pick a model from a provider's catalog."""
        models = metadata.models
        if required_capability:
            models = [m for m in models if getattr(m.capabilities, required_capability, False)]
        if preferred_model:
            for m in models:
                if m.name == preferred_model or m.id == preferred_model:
                    return m.name
            # Explicit model requested: still allow it if no catalog match.
            return preferred_model
        return models[0].name if models else None

    def rank_providers(
        self,
        category: ProviderCategory = ProviderCategory.LLM,
        *,
        preferred_model: Optional[str] = None,
        required_capability: Optional[str] = None,
        exclude: Optional[List[str]] = None,
        include_unauthenticated: bool = True,
        preferred_providers: Optional[List[str]] = None,
    ) -> List[Tuple[str, Optional[str]]]:
        """Return ranked (provider, model) pairs for the requested category."""
        excluded = {p.lower() for p in (exclude or [])}
        preferred = [p.lower() for p in (preferred_providers or [])]
        candidates: List[Tuple[float, str, Optional[str]]] = []

        for name, metadata in self.registry._metadata.items():
            if name in excluded or metadata.category != category:
                continue
            if metadata.status in (ProviderStatus.UNAVAILABLE, ProviderStatus.MAINTENANCE):
                continue
            if not self.circuit_breakers.is_available(name):
                continue

            model = self.select_model(metadata, preferred_model, required_capability)
            if not model and required_capability:
                continue

            authenticated = has_credentials(metadata)
            if not authenticated and not include_unauthenticated:
                continue

            score = self._score(name, metadata, authenticated, preferred)
            candidates.append((score, name, model))

        candidates.sort(key=lambda item: (-item[0], item[1]))
        return [(name, model) for _, name, model in candidates]

    def _score(
        self,
        name: str,
        metadata: ProviderMetadata,
        authenticated: bool,
        preferred: List[str],
    ) -> float:
        score = 0.0
        if authenticated:
            score += 1000.0
        if name in preferred:
            score += 500.0 - preferred.index(name)
        if metadata.status == ProviderStatus.AVAILABLE:
            score += 30.0
        elif metadata.status == ProviderStatus.DEGRADED:
            score += 5.0
        elif metadata.status == ProviderStatus.RATE_LIMITED:
            score += 1.0

        if metadata.success_rate is not None:
            score += metadata.success_rate * 20.0
        if metadata.response_time_avg is not None:
            score += 1000.0 / (metadata.response_time_avg + 100.0)
        if metadata.rate_limits.requests_per_day:
            score += min(metadata.rate_limits.requests_per_day / 1000.0, 10.0)

        breaker = self.circuit_breakers.get(name)
        if breaker.state.value == "half_open":
            score -= 25.0
        return score

    def to_dict(self) -> Dict[str, Any]:
        return {
            "circuit_breakers": self.circuit_breakers.to_dict(),
            "providers_with_credentials": sorted(
                name for name, meta in self.registry._metadata.items() if has_credentials(meta)
            ),
        }
