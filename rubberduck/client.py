"""LLM client — talks to GLM via 9router (OpenAI-compatible endpoint)."""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field

from dotenv import load_dotenv
from openai import OpenAI, APITimeoutError, APIConnectionError, RateLimitError

from .session import save_session, load_session

load_dotenv()


# Retry config for transient LLM errors
MAX_RETRIES = max(1, int(os.getenv("RUBBERDUCK_MAX_RETRIES", "3")))
RETRY_BASE_DELAY = float(os.getenv("RUBBERDUCK_RETRY_DELAY", "1.0"))
LLM_TIMEOUT = float(os.getenv("RUBBERDUCK_TIMEOUT", "30"))


@dataclass
class DuckConfig:
    base_url: str = field(default_factory=lambda: os.getenv("ROUTER_BASE_URL", "http://localhost:20128/v1"))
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
            timeout=LLM_TIMEOUT,
        )
        self.messages: list[dict[str, str]] = []

    def set_system(self, system_prompt: str) -> None:
        """Set the system prompt that locks rubberduck into question-only mode."""
        self.messages = [{"role": "system", "content": system_prompt}]

    def switch_tone(self, tone_name: str, system_prompt: str) -> None:
        """Switch tone mid-session without discarding conversation history."""
        self.config.tone = tone_name.strip().lower()
        if self.messages and self.messages[0].get("role") == "system":
            self.messages[0]["content"] = system_prompt
        else:
            self.messages.insert(0, {"role": "system", "content": system_prompt})

    def seed(self, context: str) -> None:
        """Seed the conversation with user context (file contents, bug description, etc.)."""
        if context:
            self.messages.append({"role": "user", "content": context})

    def _call_llm(self) -> str:
        """Call the LLM with retry on transient errors. Returns question text."""
        attempts = max(1, MAX_RETRIES)
        last_error = None
        for attempt in range(attempts):
            try:
                response = self.client.chat.completions.create(
                    model=self.config.model,
                    messages=self.messages,
                    temperature=0.7,
                    max_tokens=200,
                )
                return (response.choices[0].message.content or "").strip()
            except (APITimeoutError, APIConnectionError, RateLimitError) as e:
                last_error = e
                if attempt < attempts - 1:
                    delay = RETRY_BASE_DELAY * (2 ** attempt)
                    time.sleep(delay)
                continue
        assert last_error is not None
        raise last_error

    def ask(self, user_input: str) -> str:
        """Send user input, get rubberduck's next question back."""
        self.messages.append({"role": "user", "content": user_input})
        question = self._call_llm()
        self.messages.append({"role": "assistant", "content": question})
        return question

    def first_question(self) -> str:
        """Get the opening question (after system + context are set)."""
        question = self._call_llm()
        self.messages.append({"role": "assistant", "content": question})
        return question

    @property
    def history(self) -> list[dict[str, str]]:
        """Full message history (system + all turns)."""
        return list(self.messages)

    def save(self, name: str) -> None:
        """Save current session to SQLite by name."""
        save_session(name, self.messages, self.config.tone, self.config.model)

    def restore(self, name: str) -> bool:
        """Load a saved session by name. Returns True if found."""
        data = load_session(name)
        if data is None:
            return False
        self.messages = data["messages"]
        self.config.tone = data["tone"]
        self.config.model = data["model"]
        return True
