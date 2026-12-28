"""
Conversation Memory

Multi-turn conversation state with system prompts, message-budget trimming,
optional JSON persistence, and streaming support.
"""

import json
import os
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

from .models import ResponseResult
from .streaming import StreamChunk


def _safe_id(session_id: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]", "_", session_id)


@dataclass
class Message:
    role: str
    content: str
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {"role": self.role, "content": self.content, "metadata": self.metadata}

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Message":
        return cls(
            role=data.get("role", "user"),
            content=data.get("content", ""),
            metadata=data.get("metadata", {}),
        )


class Conversation:
    """A single multi-turn conversation."""

    def __init__(
        self,
        session_id: Optional[str] = None,
        *,
        system_prompt: Optional[str] = None,
        max_messages: int = 20,
        persist_path: Optional[str] = None,
    ):
        self.session_id = session_id or uuid.uuid4().hex[:12]
        self.system_prompt = system_prompt
        self.max_messages = max(2, max_messages)
        self.persist_path = persist_path
        self.messages: List[Message] = []
        self.created_at = datetime.now().isoformat()
        self.updated_at = self.created_at

    def add(self, role: str, content: str, **metadata: Any) -> Message:
        msg = Message(role=role, content=content, metadata=metadata)
        self.messages.append(msg)
        self.updated_at = datetime.now().isoformat()
        self._trim()
        return msg

    def add_user(self, content: str, **metadata: Any) -> Message:
        return self.add("user", content, **metadata)

    def add_assistant(self, content: str, **metadata: Any) -> Message:
        return self.add("assistant", content, **metadata)

    def _trim(self):
        if len(self.messages) > self.max_messages:
            self.messages = self.messages[-self.max_messages :]

    def as_messages(self) -> List[Dict[str, Any]]:
        """Return messages formatted for provider chat APIs."""
        result: List[Dict[str, Any]] = []
        if self.system_prompt:
            result.append({"role": "system", "content": self.system_prompt})
        result.extend({"role": m.role, "content": m.content} for m in self.messages)
        return result

    def clear(self):
        self.messages.clear()
        self.updated_at = datetime.now().isoformat()
        self.save()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "session_id": self.session_id,
            "system_prompt": self.system_prompt,
            "max_messages": self.max_messages,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "messages": [m.to_dict() for m in self.messages],
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any], persist_path: Optional[str] = None) -> "Conversation":
        conv = cls(
            session_id=data.get("session_id"),
            system_prompt=data.get("system_prompt"),
            max_messages=data.get("max_messages", 20),
            persist_path=persist_path,
        )
        conv.created_at = data.get("created_at", conv.created_at)
        conv.updated_at = data.get("updated_at", conv.updated_at)
        conv.messages = [Message.from_dict(m) for m in data.get("messages", [])]
        return conv

    def save(self):
        if not self.persist_path:
            return
        path = Path(self.persist_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(self.to_dict(), ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)

    @classmethod
    def load(cls, session_id: str, persist_dir: str) -> Optional["Conversation"]:
        path = Path(persist_dir) / f"{_safe_id(session_id)}.json"
        if not path.exists():
            return None
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls.from_dict(data, persist_path=str(path))


class ConversationManager:
    """Manages multiple conversations and ties them to a FreeLLMAPI instance."""

    def __init__(self, api: Any, persist_dir: Optional[str] = None, max_messages: int = 20):
        self.api = api
        self.persist_dir = persist_dir
        self.max_messages = max_messages
        self._conversations: Dict[str, Conversation] = {}

    def _path(self, session_id: str) -> Optional[str]:
        if not self.persist_dir:
            return None
        return str(Path(self.persist_dir) / f"{_safe_id(session_id)}.json")

    def get(
        self,
        session_id: Optional[str] = None,
        *,
        system_prompt: Optional[str] = None,
        max_messages: Optional[int] = None,
    ) -> Conversation:
        sid = session_id or uuid.uuid4().hex[:12]
        if sid in self._conversations:
            conv = self._conversations[sid]
            if system_prompt is not None:
                conv.system_prompt = system_prompt
            return conv

        conv = Conversation.load(sid, self.persist_dir) if self.persist_dir else None
        if conv is None:
            conv = Conversation(
                sid,
                system_prompt=system_prompt,
                max_messages=max_messages or self.max_messages,
                persist_path=self._path(sid),
            )
        elif system_prompt is not None:
            conv.system_prompt = system_prompt
        self._conversations[sid] = conv
        return conv

    def delete(self, session_id: str) -> bool:
        conv = self._conversations.pop(session_id, None)
        if self.persist_dir:
            path = Path(self._path(session_id))
            if path.exists():
                path.unlink()
        return conv is not None or (self.persist_dir and Path(self._path(session_id)).exists())

    def list_sessions(self) -> List[str]:
        sessions = set(self._conversations)
        if self.persist_dir and os.path.isdir(self.persist_dir):
            sessions.update(p.stem for p in Path(self.persist_dir).glob("*.json"))
        return sorted(sessions)

    async def chat(
        self,
        session_id: str,
        message: str,
        *,
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> ResponseResult:
        conv = self.get(session_id, system_prompt=system_prompt)
        conv.add_user(message)
        result = await self.api.chat(conv.as_messages(), **kwargs)
        if result.success and result.content:
            conv.add_assistant(result.content, provider=result.provider, model=result.model)
        conv.save()
        return result

    async def stream(
        self,
        session_id: str,
        message: str,
        *,
        system_prompt: Optional[str] = None,
        **kwargs: Any,
    ) -> AsyncIterator[StreamChunk]:
        conv = self.get(session_id, system_prompt=system_prompt)
        conv.add_user(message)
        parts: List[str] = []
        provider = ""
        model = ""
        async for chunk in self.api.stream(conv.as_messages(), **kwargs):
            if chunk.finish_reason == "error":
                raise RuntimeError(chunk.metadata.get("error", "Streaming failed"))
            if chunk.content:
                parts.append(chunk.content)
                provider = chunk.provider or provider
                model = chunk.model or model
            yield chunk
        if parts:
            conv.add_assistant("".join(parts), provider=provider, model=model)
            conv.save()
