"""LLM client — talks to GLM via 9router (OpenAI-compatible endpoint)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field

from dotenv import load_dotenv
from openai import OpenAI

load_dotenv()


@dataclass
class DuckConfig:
    base_url: str = field(default_factory=lambda: os.getenv("ROUTER_BASE_URL", "http://localhost:20128"))
    api_key: str = field(default_factory=lambda: os.getenv("ROUTER_API_KEY", "9router"))
    model: str = field(default_factory=lambda: os.getenv("RUBBERDUCK_MODEL", "glm-4.6"))
    tone: str = field(default_factory=lambda: os.getenv("RUBBERDUCK_TONE", "stoic"))
    max_turns: int = field(default_factory=lambda: int(os.getenv("RUBBERDUCK_MAX_TURNS", "0")))


class DuckClient:
    """Wraps the LLM. The only thing it does is ask questions."""

    def __init__(self, config: DuckConfig | None = None):
        self.config = config or DuckConfig()
        self.client = OpenAI(
            base_url=self.config.base_url,
            api_key=self.config.api_key,
        )
        self.messages: list[dict[str, str]] = []

    def set_system(self, system_prompt: str) -> None:
        """Set the system prompt that locks rubberduck into question-only mode."""
        self.messages = [{"role": "system", "content": system_prompt}]

    def seed(self, context: str) -> None:
        """Seed the conversation with user context (file contents, bug description, etc.)."""
        if context:
            self.messages.append({"role": "user", "content": context})

    def ask(self, user_input: str) -> str:
        """Send user input, get rubberduck's next question back."""
        self.messages.append({"role": "user", "content": user_input})
        response = self.client.chat.completions.create(
            model=self.config.model,
            messages=self.messages,
            temperature=0.7,
            max_tokens=200,
        )
        question = response.choices[0].message.content.strip()
        self.messages.append({"role": "assistant", "content": question})
        return question

    def first_question(self) -> str:
        """Get the opening question (after system + context are set)."""
        response = self.client.chat.completions.create(
            model=self.config.model,
            messages=self.messages,
            temperature=0.7,
            max_tokens=200,
        )
        question = response.choices[0].message.content.strip()
        self.messages.append({"role": "assistant", "content": question})
        return question

    @property
    def history(self) -> list[dict[str, str]]:
        """Full message history (system + all turns)."""
        return list(self.messages)
