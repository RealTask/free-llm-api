"""
Prompt Templates

Safe string formatting and few-shot message construction.
"""

import string
from typing import Any, Dict, List, Optional, Sequence


class PromptTemplate:
    """A reusable prompt template with named ``{variables}``."""

    def __init__(self, template: str, *, system: Optional[str] = None):
        self.template = template
        self.system = system
        # Validate placeholders upfront
        for _, field, _, _ in string.Formatter().parse(template):
            if field and ", " in field:
                raise ValueError(f"Invalid placeholder: {field}")

    def format(self, **variables: Any) -> str:
        return self.template.format(**variables)

    def render_messages(self, **variables: Any) -> List[Dict[str, str]]:
        messages: List[Dict[str, str]] = []
        if self.system:
            messages.append({"role": "system", "content": self.system.format(**variables)})
        messages.append({"role": "user", "content": self.format(**variables)})
        return messages

    def __call__(self, **variables: Any) -> List[Dict[str, str]]:
        return self.render_messages(**variables)


def few_shot_messages(
    examples: Sequence[Dict[str, str]],
    query: str,
    *,
    system: Optional[str] = None,
    input_key: str = "input",
    output_key: str = "output",
) -> List[Dict[str, str]]:
    """Build a few-shot chat message list from input/output pairs."""
    messages: List[Dict[str, str]] = []
    if system:
        messages.append({"role": "system", "content": system})
    for example in examples:
        messages.append({"role": "user", "content": example[input_key]})
        messages.append({"role": "assistant", "content": example[output_key]})
    messages.append({"role": "user", "content": query})
    return messages
