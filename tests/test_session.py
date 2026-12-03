"""Tests for session storage — SQLite save/load/list/delete."""

import json
from pathlib import Path

import pytest

from rubberduck.session import (
    save_session,
    load_session,
    list_sessions,
    delete_session,
    DEFAULT_DB_PATH,
)


@pytest.fixture
def db_path(tmp_path):
    """Use a temp DB for each test."""
    return str(tmp_path / "test_sessions.db")


@pytest.fixture
def sample_messages():
    return [
        {"role": "system", "content": "You are rubberduck..."},
        {"role": "user", "content": "I have a null pointer"},
        {"role": "assistant", "content": "What line throws it?"},
    ]


class TestSaveAndLoad:
    def test_save_then_load(self, db_path, sample_messages):
        save_session("auth-bug", sample_messages, "stoic", "glm-5.2", db_path)
        loaded = load_session("auth-bug", db_path)
        assert loaded is not None
        assert loaded["messages"] == sample_messages
        assert loaded["tone"] == "stoic"
        assert loaded["model"] == "glm-5.2"

    def test_load_nonexistent_returns_none(self, db_path):
        result = load_session("nonexistent", db_path)
        assert result is None

    def test_save_overwrite_updates_session(self, db_path, sample_messages):
        save_session("auth-bug", sample_messages, "stoic", "glm-5.2", db_path)
        updated_messages = sample_messages + [{"role": "user", "content": "line 42"}]
        save_session("auth-bug", updated_messages, "socratic", "glm-5.2", db_path)
        loaded = load_session("auth-bug", db_path)
        assert len(loaded["messages"]) == 4
        assert loaded["tone"] == "socratic"

    def test_save_multiple_sessions(self, db_path, sample_messages):
        save_session("bug1", sample_messages, "stoic", "glm", db_path)
        save_session("bug2", sample_messages, "curious", "glm", db_path)
        loaded1 = load_session("bug1", db_path)
        loaded2 = load_session("bug2", db_path)
        assert loaded1 is not None
        assert loaded2 is not None

    def test_messages_roundtrip_json(self, db_path, sample_messages):
        """Ensure messages with special characters survive JSON round-trip."""
        messages = [
            {"role": "user", "content": "code with `backticks` and \"quotes\" and émojis 🐤"},
        ]
        save_session("special", messages, "stoic", "glm", db_path)
        loaded = load_session("special", db_path)
        assert loaded["messages"][0]["content"] == "code with `backticks` and \"quotes\" and émojis 🐤"


class TestListSessions:
    def test_list_empty(self, db_path):
        sessions = list_sessions(db_path)
        assert sessions == []

    def test_list_returns_all(self, db_path, sample_messages):
        save_session("bug1", sample_messages, "stoic", "glm", db_path)
        save_session("bug2", sample_messages, "curious", "glm", db_path)
        sessions = list_sessions(db_path)
        assert len(sessions) == 2
        names = [s["name"] for s in sessions]
        assert "bug1" in names
        assert "bug2" in names

    def test_list_newest_first(self, db_path, sample_messages):
        save_session("old", sample_messages, "stoic", "glm", db_path)
        save_session("new", sample_messages, "stoic", "glm", db_path)
        sessions = list_sessions(db_path)
        assert sessions[0]["name"] == "new"

    def test_list_has_metadata(self, db_path, sample_messages):
        save_session("auth", sample_messages, "stoic", "glm-5.2", db_path)
        sessions = list_sessions(db_path)
        assert "tone" in sessions[0]
        assert "model" in sessions[0]
        assert "created_at" in sessions[0]
        assert "updated_at" in sessions[0]


class TestDeleteSession:
    def test_delete_existing(self, db_path, sample_messages):
        save_session("auth", sample_messages, "stoic", "glm", db_path)
        assert delete_session("auth", db_path) is True
        assert load_session("auth", db_path) is None

    def test_delete_nonexistent(self, db_path):
        assert delete_session("nonexistent", db_path) is False

    def test_delete_does_not_affect_others(self, db_path, sample_messages):
        save_session("bug1", sample_messages, "stoic", "glm", db_path)
        save_session("bug2", sample_messages, "stoic", "glm", db_path)
        delete_session("bug1", db_path)
        assert load_session("bug1", db_path) is None
        assert load_session("bug2", db_path) is not None


class TestDuckClientSessionIntegration:
    """Test that DuckClient.save() and restore() work with the session module."""

    def test_client_save_and_restore(self, db_path):
        from unittest.mock import MagicMock, patch
        from rubberduck.client import DuckClient, DuckConfig

        config = DuckConfig(base_url="http://fake", api_key="k", model="m", tone="stoic")
        with patch("rubberduck.client.OpenAI"):
            client = DuckClient(config)
            client.set_system("sys prompt")
            client.seed("my bug context")

            # Mock save_session to use our test DB
            with patch("rubberduck.client.save_session") as mock_save, \
                 patch("rubberduck.client.load_session") as mock_load:
                client.save("test-session")
                mock_save.assert_called_once_with(
                    "test-session", client.messages, "stoic", "m"
                )

                # Simulate load returning the saved data
                mock_load.return_value = {
                    "messages": client.messages,
                    "tone": "stoic",
                    "model": "m",
                }
                assert client.restore("test-session") is True
                mock_load.assert_called_once_with("test-session")

    def test_save_empty_name_raises_value_error(self, db_path, sample_messages):
        with pytest.raises(ValueError):
            save_session("   ", sample_messages, "stoic", "m", db_path)

    def test_client_restore_nonexistent(self):
        from unittest.mock import MagicMock, patch
        from rubberduck.client import DuckClient, DuckConfig

        config = DuckConfig(base_url="http://fake", api_key="k", model="m", tone="stoic")
        with patch("rubberduck.client.OpenAI"):
            with patch("rubberduck.client.load_session", return_value=None):
                client = DuckClient(config)
                assert client.restore("nonexistent") is False
