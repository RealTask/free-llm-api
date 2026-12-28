"""Compatibility shim for the legacy top-level ``web`` package.

Use ``free_llm_api.web`` instead.
"""

from free_llm_api.web import *  # noqa: F401,F403
from free_llm_api.web import __all__  # noqa: F401
