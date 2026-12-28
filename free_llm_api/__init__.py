"""
Free LLM API - Advanced Edition

A comprehensive, production-ready library for accessing free LLM API providers.

This package provides:
- Unified interface to 30+ free AI providers
- Advanced orchestration with load balancing and fallback
- Comprehensive streaming support
- Multi-level caching
- Health monitoring and benchmarking
- CLI and web server interfaces
- Rate limiting and retry logic

Example usage:
    from free_llm_api import FreeLLMAPI
    
    # Initialize
    api = FreeLLMAPI()
    
    # Chat with automatic provider selection
    response = await api.chat("What is machine learning?")
    
    # Use specific provider
    response = await api.chat("What is AI?", provider="groq", model="llama-3.1-8b-instant")
    
    # Streaming
    async for chunk in api.stream("Tell me a story"):
        print(chunk, end="", flush=True)
"""

from core import (
    ProviderRegistry,
    ProviderDiscovery,
    StreamingResponse,
    AsyncStreamingManager,
    ResponseCache,
    EmbeddingCache,
    ImageCache,
    CacheConfig,
    ProviderOrchestrator,
    LoadBalancer,
    FallbackManager,
    RoutingStrategyManager as RoutingStrategy,
)
from middleware import (
    AdvancedRateLimiter,
    TokenBucketRateLimiter,
    SlidingWindowRateLimiter,
    RateLimitConfig,
    AdvancedRetry,
    RetryConfig,
)
from services import (
    HealthMonitor,
    HealthCheckResult,
    HealthCheckConfig,
    BenchmarkRunner,
    BenchmarkConfig,
    BenchmarkResult,
)

# Advanced v2.1 components
from core.smart_router import SmartRouter
from core.conversation import Conversation, ConversationManager
from core.batch import BatchResult, batch_chat, batch_embed
from core.structured import JsonResult, chat_json, parse_json, validate_schema
from core.prompts import PromptTemplate, few_shot_messages
from middleware.circuit_breaker import (
    CircuitBreaker,
    CircuitBreakerConfig,
    CircuitBreakerRegistry,
    CircuitState,
)
from services.telemetry import Telemetry

# Main API class and config
from .api import FreeLLMAPI, FreeLLMAPIConfig, get_api, initialize_api

__all__ = [
    # Core
    "ProviderRegistry",
    "ProviderDiscovery",
    "StreamingResponse",
    "AsyncStreamingManager",
    "ResponseCache",
    "EmbeddingCache",
    "ImageCache",
    "CacheConfig",
    "ProviderOrchestrator",
    "LoadBalancer",
    "FallbackManager",
    "RoutingStrategy",
    
    # Middleware
    "AdvancedRateLimiter",
    "TokenBucketRateLimiter",
    "SlidingWindowRateLimiter",
    "RateLimitConfig",
    "AdvancedRetry",
    "RetryConfig",
    
    # Services
    "HealthMonitor",
    "HealthCheckResult",
    "HealthCheckConfig",
    "BenchmarkRunner",
    "BenchmarkConfig",
    "BenchmarkResult",
    
    # Advanced capabilities
    "SmartRouter",
    "Conversation",
    "ConversationManager",
    "BatchResult",
    "batch_chat",
    "batch_embed",
    "JsonResult",
    "chat_json",
    "parse_json",
    "validate_schema",
    "PromptTemplate",
    "few_shot_messages",
    "CircuitBreaker",
    "CircuitBreakerConfig",
    "CircuitBreakerRegistry",
    "CircuitState",
    "Telemetry",

    # Main API
    "FreeLLMAPI",
    "FreeLLMAPIConfig",
    "get_api",
    "initialize_api",
]

# Version
__version__ = "2.1.0"
__author__ = "Real Task"
__description__ = "Advanced Free LLM API - Production-ready AI provider library"
