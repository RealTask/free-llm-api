"""
Advanced CLI Commands

Structured JSON, batch, conversation, metrics, key status, and circuit commands.
"""

import json
import sys
from typing import Any, Dict, List, Optional

from .commands import BaseCommand, CommandResult


def _pop_option(args: List[str], flag: str, default: Optional[str] = None) -> tuple:
    """Extract ``--flag value`` or ``--flag=value`` from an argument list."""
    remaining = []
    value = default
    i = 0
    while i < len(args):
        arg = args[i]
        if arg == flag and i + 1 < len(args):
            value = args[i + 1]
            i += 2
            continue
        if arg.startswith(flag + "="):
            value = arg.split("=", 1)[1]
            i += 1
            continue
        remaining.append(arg)
        i += 1
    return value, remaining


class JsonCommand(BaseCommand):
    """Ask for a validated JSON response."""

    async def execute(self, args: List[str]) -> CommandResult:
        schema_path, args = _pop_option(args, "--schema")
        attempts_str, args = _pop_option(args, "--attempts", "3")
        provider, args = _pop_option(args, "--provider")
        model, args = _pop_option(args, "--model")
        prompt = " ".join(args).strip()
        if not prompt:
            return CommandResult(False, "Usage: json <prompt> [--schema file.json] [--attempts N]", error="No prompt provided")

        schema = None
        if schema_path:
            try:
                with open(schema_path, encoding="utf-8") as handle:
                    schema = json.load(handle)
            except (OSError, ValueError) as exc:
                return CommandResult(False, "Invalid schema", error=str(exc))

        try:
            result = await self.api.chat_json(
                prompt,
                schema=schema,
                max_attempts=int(attempts_str),
                provider=provider,
                model=model,
            )
            print(json.dumps(result.to_dict(), indent=2, ensure_ascii=False))
            return CommandResult(
                result.valid,
                "Valid JSON" if result.valid else "Invalid JSON",
                data=result.to_dict(),
                error=result.error,
            )
        except Exception as exc:
            return CommandResult(False, "JSON request failed", error=str(exc))

    def get_help(self) -> str:
        return "json <prompt> [--schema file.json] [--attempts N] [--provider p] [--model m]"

    def get_usage(self) -> str:
        return "json <prompt> [--schema file.json]"


class BatchCommand(BaseCommand):
    """Run multiple prompts concurrently."""

    async def execute(self, args: List[str]) -> CommandResult:
        file_path, args = _pop_option(args, "--file")
        concurrency, args = _pop_option(args, "--concurrency", str(self.api.config.max_concurrency))
        provider, args = _pop_option(args, "--provider")
        model, args = _pop_option(args, "--model")
        embed, args = _pop_option(args, "--embed")

        if file_path:
            try:
                with open(file_path, encoding="utf-8") as handle:
                    items = [line.strip() for line in handle if line.strip()]
            except OSError as exc:
                return CommandResult(False, "Could not read file", error=str(exc))
        else:
            items = args

        if not items:
            return CommandResult(False, "Usage: batch <prompt1> <prompt2> ... [--file prompts.txt]", error="No items")

        kwargs: Dict[str, Any] = {"max_concurrency": max(1, int(concurrency))}
        if provider:
            kwargs["provider"] = provider
        if model:
            kwargs["model"] = model

        try:
            results = await (self.api.batch_embed(items, **kwargs) if embed else self.api.batch_chat(items, **kwargs))
            payload = [r.to_dict() for r in results]
            print(json.dumps(payload, indent=2, ensure_ascii=False))
            succeeded = sum(1 for r in results if r.success)
            return CommandResult(True, f"{succeeded}/{len(results)} succeeded", data=payload)
        except Exception as exc:
            return CommandResult(False, "Batch failed", error=str(exc))

    def get_help(self) -> str:
        return "batch <prompt1> <prompt2> ... [--file prompts.txt] [--embed] [--concurrency N]"

    def get_usage(self) -> str:
        return "batch <prompt...> [--file prompts.txt]"


class ConversationCommand(BaseCommand):
    """Interactive multi-turn conversation with memory."""

    async def execute(self, args: List[str]) -> CommandResult:
        system, args = _pop_option(args, "--system")
        provider, args = _pop_option(args, "--provider")
        session_id = args[0] if args else "default"

        conv = self.api.conversation(session_id, system_prompt=system)
        kwargs: Dict[str, Any] = {}
        if provider:
            kwargs["provider"] = provider

        print(f"Conversation '{session_id}' ({len(conv.messages)} previous messages). Type 'exit' to leave.")
        while True:
            try:
                user_text = input("you> ").strip()
            except (EOFError, KeyboardInterrupt):
                print()
                break
            if not user_text or user_text.lower() in ("exit", "quit"):
                break
            result = await self.api.conversations.chat(session_id, user_text, **kwargs)
            if result.success:
                print(f"ai> {result.content}  [{result.provider}/{result.model}]")
            else:
                print(f"error> {result.error}")

        return CommandResult(True, f"Conversation '{session_id}' saved", data=conv.to_dict())

    def get_help(self) -> str:
        return "conversation [session_id] [--system 'You are helpful'] [--provider p]"

    def get_usage(self) -> str:
        return "conversation [session_id]"


class MetricsCommand(BaseCommand):
    """Display rolling-window telemetry."""

    async def execute(self, args: List[str]) -> CommandResult:
        fmt = args[0] if args else "json"
        try:
            output = self.api.export_metrics(fmt)
            print(output, end="" if output.endswith("\n") else "\n")
            return CommandResult(True, "Metrics", data=self.api.get_metrics())
        except Exception as exc:
            return CommandResult(False, "Metrics failed", error=str(exc))

    def get_help(self) -> str:
        return "metrics [json|prometheus]"

    def get_usage(self) -> str:
        return "metrics [json|prometheus]"


class KeysCommand(BaseCommand):
    """Show which providers have API keys configured."""

    async def execute(self, args: List[str]) -> CommandResult:
        status = self.api.get_key_status()
        ready = [name for name, ok in status.items() if ok]
        missing = [name for name, ok in status.items() if not ok]
        print(f"Configured ({len(ready)}): {', '.join(ready) or 'none'}")
        print(f"Not configured ({len(missing)}): {', '.join(missing) or 'none'}")
        return CommandResult(True, f"{len(ready)}/{len(status)} providers configured", data=status)

    def get_help(self) -> str:
        return "keys"

    def get_usage(self) -> str:
        return "keys"


class CircuitsCommand(BaseCommand):
    """Inspect or reset circuit breaker states."""

    async def execute(self, args: List[str]) -> CommandResult:
        if "--reset" in args:
            target = None
            idx = args.index("--reset")
            if idx + 1 < len(args):
                target = args[idx + 1]
            self.api.reset_circuits(target)
            print(f"Reset circuits for {target or 'all providers'}")
            return CommandResult(True, "Circuits reset")

        states = self.api.circuit_breakers.to_dict()
        print(json.dumps(states, indent=2))
        return CommandResult(True, f"{len(states)} circuits", data=states)

    def get_help(self) -> str:
        return "circuits [--reset [provider]]"

    def get_usage(self) -> str:
        return "circuits"
