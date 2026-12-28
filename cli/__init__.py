"""
CLI Package

Command-line interface for the free LLM API.
"""

from .main import main, CLIApp
from .commands import (
    ChatCommand,
    ListCommand,
    InfoCommand,
    BenchmarkCommand,
    HealthCommand,
    ConfigCommand,
)
from .advanced import (
    JsonCommand,
    BatchCommand,
    ConversationCommand,
    MetricsCommand,
    KeysCommand,
    CircuitsCommand,
)

__all__ = [
    "main",
    "CLIApp",
    "ChatCommand",
    "ListCommand",
    "InfoCommand",
    "BenchmarkCommand",
    "HealthCommand",
    "ConfigCommand",
    "JsonCommand",
    "BatchCommand",
    "ConversationCommand",
    "MetricsCommand",
    "KeysCommand",
    "CircuitsCommand",
]
