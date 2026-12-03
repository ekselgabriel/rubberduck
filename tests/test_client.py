"""Tests for DuckClient — mocked LLM, no real API calls."""

from unittest.mock import MagicMock, patch

import pytest
from openai import APIConnectionError, APITimeoutError, AuthenticationError

from rubberduck.client import DuckClient, DuckConfig
from rubberduck.prompts import get_tone


@pytest.fixture
def config():
    return DuckConfig(
        base_url="http://fake:9999/v1",
        api_key="fake-key",
        model="fake-model",
        tone="stoic",
        max_turns=0,
    )


@pytest.fixture
def mock_response():
    """Build a fake OpenAI chat completion response."""
    def _make(content: str):
        msg = MagicMock()
        msg.content = content
        choice = MagicMock()
        choice.message = msg
        resp = MagicMock()
        resp.choices = [choice]
        return resp
    return _make


class TestDuckConfig:
    def test_defaults(self):
        cfg = DuckConfig()
        assert cfg.base_url
        assert cfg.api_key
        assert cfg.model
        assert cfg.tone == "stoic"

    def test_custom_values(self):
        cfg = DuckConfig(base_url="http://x", api_key="k", model="m", tone="curious")
        assert cfg.base_url == "http://x"
        assert cfg.tone == "curious"


class TestDuckClientMessageManagement:
    def test_set_system_replaces_messages(self, config):
        client = DuckClient(config)
        client.messages.append({"role": "user", "content": "old"})
        client.set_system("new system prompt")
        assert len(client.messages) == 1
        assert client.messages[0]["role"] == "system"
        assert client.messages[0]["content"] == "new system prompt"

    def test_seed_adds_user_message(self, config):
        client = DuckClient(config)
        client.set_system("sys")
        client.seed("here is my code")
        assert len(client.messages) == 2
        assert client.messages[1]["role"] == "user"
        assert "here is my code" in client.messages[1]["content"]

    def test_seed_empty_does_nothing(self, config):
        client = DuckClient(config)
        client.set_system("sys")
        client.seed("")
        assert len(client.messages) == 1  # system only, empty seed adds nothing

    def test_history_returns_copy(self, config):
        client = DuckClient(config)
        client.set_system("sys")
        h = client.history
        h.append({"role": "user", "content": "tampered"})
        # Original should be unaffected
        assert len(client.messages) == 1

    def test_switch_tone_preserves_history(self, config):
        client = DuckClient(config)
        client.set_system("old system")
        client.seed("my bug")
        client.switch_tone("curious", "curious system")

        assert client.config.tone == "curious"
        assert len(client.messages) == 2
        assert client.messages[0] == {"role": "system", "content": "curious system"}
        assert client.messages[1] == {"role": "user", "content": "my bug"}


class TestDuckClientAsk:
    @patch("rubberduck.client.OpenAI")
    def test_ask_appends_user_and_assistant(self, mock_openai_cls, config, mock_response):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = mock_response("Why did you do that?")

        client = DuckClient(config)
        client.set_system("sys")
        question = client.ask("I did X because Y")

        assert question == "Why did you do that?"
        # system + user input + assistant response = 3 messages
        assert len(client.messages) == 3
        assert client.messages[1]["role"] == "user"
        assert client.messages[2]["role"] == "assistant"
        assert client.messages[2]["content"] == "Why did you do that?"

    @patch("rubberduck.client.OpenAI")
    def test_first_question_no_user_input(self, mock_openai_cls, config, mock_response):
        """first_question sends only system (+ optional seed), no user message."""
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = mock_response("What are you trying to do?")

        client = DuckClient(config)
        client.set_system("sys")
        q = client.first_question()

        assert q == "What are you trying to do?"
        assert len(client.messages) == 2  # system + assistant
        # At call time only system was in messages; assistant appended after response
        call_messages = mock_client.chat.completions.create.call_args[1]["messages"]
        assert call_messages[0]["role"] == "system"

    @patch("rubberduck.client.OpenAI")
    def test_first_question_with_seed(self, mock_openai_cls, config, mock_response):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = mock_response("Which line?")

        client = DuckClient(config)
        client.set_system("sys")
        client.seed("here is my bug")
        q = client.first_question()

        assert q == "Which line?"
        # system + seed(user) + assistant = 3
        assert len(client.messages) == 3

    @patch("rubberduck.client.OpenAI")
    def test_ask_strips_whitespace(self, mock_openai_cls, config, mock_response):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = mock_response("  trimmed question?  \n")

        client = DuckClient(config)
        client.set_system("sys")
        q = client.ask("input")

        assert q == "trimmed question?"


class TestDuckClientRetry:
    @patch("rubberduck.client.time.sleep")
    @patch("rubberduck.client.OpenAI")
    def test_retries_transient_timeout_and_succeeds(
        self, mock_openai_cls, mock_sleep, config, mock_response
    ):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        req = MagicMock()
        mock_client.chat.completions.create.side_effect = [
            APITimeoutError(request=req),
            APITimeoutError(request=req),
            mock_response("Recovered question?"),
        ]

        client = DuckClient(config)
        client.set_system("sys")
        q = client.ask("hello")

        assert q == "Recovered question?"
        assert mock_client.chat.completions.create.call_count == 3
        assert mock_sleep.call_count == 2

    @patch("rubberduck.client.time.sleep")
    @patch("rubberduck.client.OpenAI")
    def test_raises_after_exhausting_retries(self, mock_openai_cls, mock_sleep, config):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        req = MagicMock()
        mock_client.chat.completions.create.side_effect = APIConnectionError(request=req)

        client = DuckClient(config)
        client.set_system("sys")
        with pytest.raises(APIConnectionError):
            client.first_question()

        assert mock_client.chat.completions.create.call_count == 3

    @patch("rubberduck.client.time.sleep")
    @patch("rubberduck.client.OpenAI")
    def test_does_not_retry_auth_error(self, mock_openai_cls, mock_sleep, config):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        resp = MagicMock()
        resp.status_code = 401
        mock_client.chat.completions.create.side_effect = AuthenticationError(
            "bad key", response=resp, body=None
        )

        client = DuckClient(config)
        client.set_system("sys")
        with pytest.raises(AuthenticationError):
            client.first_question()

        assert mock_client.chat.completions.create.call_count == 1
        mock_sleep.assert_not_called()

    @patch("rubberduck.client.OpenAI")
    def test_handles_none_content_safely(self, mock_openai_cls, config, mock_response):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = mock_response(None)

        client = DuckClient(config)
        client.set_system("sys")
        assert client.first_question() == ""

    @patch("rubberduck.client.OpenAI")
    def test_max_retries_zero_still_attempts_once(
        self, mock_openai_cls, config, mock_response, monkeypatch
    ):
        monkeypatch.setattr("rubberduck.client.MAX_RETRIES", 0)
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = mock_response("One shot?")

        client = DuckClient(config)
        client.set_system("sys")
        assert client.first_question() == "One shot?"
        assert mock_client.chat.completions.create.call_count == 1
