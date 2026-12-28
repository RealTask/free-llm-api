"""
Telemetry

Lightweight, rolling-window request telemetry with latency percentiles,
token accounting, error breakdown, and Prometheus text export.
"""

import threading
import time
from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List, Optional


@dataclass
class RequestRecord:
    timestamp: float
    provider: str
    model: str
    operation: str
    latency_ms: float
    success: bool
    cached: bool = False
    tokens_input: int = 0
    tokens_output: int = 0
    error_type: Optional[str] = None


def percentile(values: List[float], p: float) -> float:
    """Compute the p-th percentile of a list of numbers (0 <= p <= 100)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    index = (len(ordered) - 1) * (p / 100.0)
    low = int(index)
    high = min(low + 1, len(ordered) - 1)
    fraction = index - low
    return ordered[low] + (ordered[high] - ordered[low]) * fraction


class Telemetry:
    """Collect rolling-window metrics for all API operations."""

    def __init__(self, window_size: int = 2000):
        self.window_size = window_size
        self._records: Deque[RequestRecord] = deque(maxlen=window_size)
        self._lock = threading.Lock()
        self._total_requests = 0
        self._started_at = time.time()

    def record(
        self,
        provider: str,
        model: str,
        latency_ms: float,
        success: bool,
        *,
        operation: str = "chat",
        cached: bool = False,
        tokens_input: int = 0,
        tokens_output: int = 0,
        error: Optional[Any] = None,
    ):
        with self._lock:
            self._total_requests += 1
            self._records.append(
                RequestRecord(
                    timestamp=time.time(),
                    provider=provider or "unknown",
                    model=model or "unknown",
                    operation=operation,
                    latency_ms=max(0.0, float(latency_ms)),
                    success=bool(success),
                    cached=bool(cached),
                    tokens_input=int(tokens_input or 0),
                    tokens_output=int(tokens_output or 0),
                    error_type=None if success else type(error).__name__ if error is not None else "unknown",
                )
            )

    def summary(self) -> Dict[str, Any]:
        """Return aggregated metrics for the current window."""
        with self._lock:
            records = list(self._records)
            total_all = self._total_requests

        if not records:
            return {
                "window_size": len(records),
                "total_requests_all_time": total_all,
                "requests": 0,
                "successes": 0,
                "failures": 0,
                "cache_hits": 0,
                "success_rate": 1.0,
                "latency_ms": {"avg": 0.0, "p50": 0.0, "p95": 0.0, "p99": 0.0},
                "tokens": {"input": 0, "output": 0, "total": 0},
                "errors": {},
                "by_provider": {},
                "by_operation": {},
            }

        latencies = [r.latency_ms for r in records]
        successes = sum(1 for r in records if r.success)
        failures = len(records) - successes
        errors = Counter(r.error_type for r in records if not r.success and r.error_type)
        by_provider: Dict[str, Dict[str, Any]] = {}
        by_operation: Dict[str, int] = Counter()

        for r in records:
            by_operation[r.operation] += 1
            bucket = by_provider.setdefault(
                r.provider,
                {"requests": 0, "successes": 0, "failures": 0, "latencies": [], "tokens": 0},
            )
            bucket["requests"] += 1
            bucket["successes"] += int(r.success)
            bucket["failures"] += int(not r.success)
            bucket["latencies"].append(r.latency_ms)
            bucket["tokens"] += r.tokens_input + r.tokens_output

        provider_summary = {
            name: {
                "requests": data["requests"],
                "successes": data["successes"],
                "failures": data["failures"],
                "success_rate": data["successes"] / data["requests"],
                "avg_latency_ms": sum(data["latencies"]) / len(data["latencies"]),
                "p95_latency_ms": percentile(data["latencies"], 95),
                "tokens": data["tokens"],
            }
            for name, data in sorted(by_provider.items())
        }

        tokens_in = sum(r.tokens_input for r in records)
        tokens_out = sum(r.tokens_output for r in records)
        return {
            "window_size": len(records),
            "total_requests_all_time": total_all,
            "uptime_seconds": round(time.time() - self._started_at, 2),
            "requests": len(records),
            "successes": successes,
            "failures": failures,
            "cache_hits": sum(1 for r in records if r.cached),
            "success_rate": successes / len(records),
            "latency_ms": {
                "avg": sum(latencies) / len(latencies),
                "p50": percentile(latencies, 50),
                "p95": percentile(latencies, 95),
                "p99": percentile(latencies, 99),
            },
            "tokens": {
                "input": tokens_in,
                "output": tokens_out,
                "total": tokens_in + tokens_out,
            },
            "errors": dict(errors),
            "by_provider": provider_summary,
            "by_operation": dict(by_operation),
        }

    def prometheus(self) -> str:
        """Export metrics in Prometheus text exposition format."""
        data = self.summary()
        lines = [
            "# HELP free_llm_api_requests_total Total requests in the current window.",
            "# TYPE free_llm_api_requests_total counter",
            f"free_llm_api_requests_total {data['requests']}",
            "# HELP free_llm_api_success_rate Success ratio in the current window.",
            "# TYPE free_llm_api_success_rate gauge",
            f"free_llm_api_success_rate {data['success_rate']:.4f}",
            "# HELP free_llm_api_latency_ms Request latency percentiles in milliseconds.",
            "# TYPE free_llm_api_latency_ms summary",
        ]
        for key in ("avg", "p50", "p95", "p99"):
            lines.append(f'free_llm_api_latency_ms{{quantile="{key}"}} {data["latency_ms"][key]:.3f}')
        lines.append("# HELP free_llm_api_tokens_total Token usage in the current window.")
        lines.append("# TYPE free_llm_api_tokens_total counter")
        lines.append(f'free_llm_api_tokens_total{{direction="input"}} {data["tokens"]["input"]}')
        lines.append(f'free_llm_api_tokens_total{{direction="output"}} {data["tokens"]["output"]}')
        for provider, stats in data["by_provider"].items():
            lines.append(
                f'free_llm_api_provider_requests_total{{provider="{provider}"}} {stats["requests"]}'
            )
        return "\n".join(lines) + "\n"

    def reset(self):
        with self._lock:
            self._records.clear()
            self._total_requests = 0
            self._started_at = time.time()
