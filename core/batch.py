"""
Batch Execution

Bounded-concurrency batch helpers that preserve input order and surface
per-item errors without cancelling the whole batch.
"""

import asyncio
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Union

from .models import ResponseResult


@dataclass
class BatchResult:
    index: int
    success: bool
    result: Optional[ResponseResult] = None
    error: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "index": self.index,
            "success": self.success,
            "error": self.error,
            "provider": self.result.provider if self.result else None,
            "model": self.result.model if self.result else None,
            "content": self.result.content if self.result else None,
        }


async def _run_batch(
    items: Sequence[Any],
    worker: Callable[[int, Any], Any],
    *,
    max_concurrency: int = 5,
    progress_callback: Optional[Callable[[int, int], None]] = None,
) -> List[Any]:
    """Execute workers with bounded concurrency and return results in input order."""
    if max_concurrency < 1:
        raise ValueError("max_concurrency must be >= 1")
    results: List[Any] = [None] * len(items)
    completed = 0
    semaphore = asyncio.Semaphore(max_concurrency)

    async def run_one(index: int, item: Any):
        nonlocal completed
        async with semaphore:
            try:
                results[index] = await worker(index, item)
            finally:
                completed += 1
                if progress_callback:
                    try:
                        progress_callback(completed, len(items))
                    except Exception:
                        pass

    await asyncio.gather(*(run_one(i, item) for i, item in enumerate(items)))
    return results


async def batch_chat(
    api: Any,
    prompts: Sequence[Union[str, List[Dict[str, Any]], Dict[str, Any]]],
    *,
    max_concurrency: int = 5,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    **kwargs: Any,
) -> List[BatchResult]:
    """Run multiple chat requests concurrently with bounded parallelism."""

    async def worker(index: int, item: Any) -> BatchResult:
        call_kwargs = dict(kwargs)
        if isinstance(item, dict):
            messages = item.get("messages", item.get("prompt", ""))
            for key in ("model", "provider", "temperature", "max_tokens", "use_cache"):
                if key in item:
                    call_kwargs[key] = item[key]
        else:
            messages = item
        try:
            result = await api.chat(messages, **call_kwargs)
            if result.success:
                return BatchResult(index=index, success=True, result=result)
            return BatchResult(index=index, success=False, result=result, error=result.error)
        except Exception as exc:
            return BatchResult(index=index, success=False, error=str(exc))

    return await _run_batch(
        prompts,
        worker,
        max_concurrency=max_concurrency,
        progress_callback=progress_callback,
    )


async def batch_embed(
    api: Any,
    texts: Sequence[str],
    *,
    max_concurrency: int = 5,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    **kwargs: Any,
) -> List[BatchResult]:
    """Generate multiple embeddings concurrently with bounded parallelism."""

    async def worker(index: int, text: str) -> BatchResult:
        try:
            result = await api.embed(text, **kwargs)
            if result.success:
                return BatchResult(index=index, success=True, result=result)
            return BatchResult(index=index, success=False, result=result, error=result.error)
        except Exception as exc:
            return BatchResult(index=index, success=False, error=str(exc))

    return await _run_batch(
        texts,
        worker,
        max_concurrency=max_concurrency,
        progress_callback=progress_callback,
    )
