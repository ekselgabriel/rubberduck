"""Tests for CLI — stdin piping, file reading, command parsing."""

from unittest.mock import MagicMock, patch

import pytest
from click.testing import CliRunner

from rubberduck.cli import main, _read_file, _read_stdin
from rubberduck.prompts import get_tone


class TestFileReading:
    def test_read_file_returns_content(self, tmp_path):
        f = tmp_path / "code.py"
        f.write_text("print('hello')\n", encoding="utf-8")
        result = _read_file(str(f))
        assert "print('hello')" in result
        assert "code.py" in result

    def test_read_file_truncates_large_file(self, tmp_path):
        f = tmp_path / "big.py"
        f.write_text("x" * 20000, encoding="utf-8")
        result = _read_file(str(f))
        assert "truncated" in result
        assert len(result) < 15000  # truncated + annotation

    def test_read_file_nonexistent_exits(self):
        with pytest.raises(SystemExit) as exc:
            _read_file("nonexistent_file_xyz.py")
        assert exc.value.code == 1

    def test_read_file_directory_exits(self, tmp_path):
        with pytest.raises(SystemExit) as exc:
            _read_file(str(tmp_path))
        assert exc.value.code == 1


class TestStdinReading:
    def test_read_stdin_returns_empty_when_tty(self):
        with patch("sys.stdin") as mock_stdin:
            mock_stdin.isatty.return_value = True
            assert _read_stdin() == ""

    def test_read_stdin_returns_data_when_piped(self):
        with patch("sys.stdin") as mock_stdin:
            mock_stdin.isatty.return_value = False
            mock_stdin.read.return_value = "piped data\n"
            assert _read_stdin() == "piped data"


class TestCLIHelp:
    def test_help_text(self):
        runner = CliRunner()
        result = runner.invoke(main, ["--help"])
        assert result.exit_code == 0
        assert "rubberduck" in result.output
        assert "Only asks" in result.output or "only asks" in result.output.lower()

    def test_version(self):
        runner = CliRunner()
        result = runner.invoke(main, ["--version"])
        assert result.exit_code == 0
        assert "0.1.0" in result.output


class TestCLISession:
    """End-to-end CLI test with mocked LLM."""

    @patch("rubberduck.client.OpenAI")
    def test_session_with_text_input(self, mock_openai_cls):
        """rubberduck 'my bug' → LLM responds with question → /quit exits."""
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client

        msg = MagicMock()
        msg.content = "What line throws the error?"
        choice = MagicMock()
        choice.message = msg
        resp = MagicMock()
        resp.choices = [choice]
        mock_client.chat.completions.create.return_value = resp

        runner = CliRunner()
        result = runner.invoke(main, ["I have a null pointer"], input="/quit\n")

        assert result.exit_code == 0
        assert "What line throws" in result.output
        assert "Questions rubberduck asked" in result.output

    @patch("rubberduck.client.OpenAI")
    def test_session_quit_shows_summary(self, mock_openai_cls):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client

        msg = MagicMock()
        msg.content = "Why do you assume it's null?"
        choice = MagicMock()
        choice.message = msg
        resp = MagicMock()
        resp.choices = [choice]
        mock_client.chat.completions.create.return_value = resp

        runner = CliRunner()
        result = runner.invoke(main, ["bug here"], input="/quit\n")

        assert result.exit_code == 0
        assert "1." in result.output  # numbered question in summary

    @patch("rubberduck.client.OpenAI")
    def test_session_with_file(self, mock_openai_cls, tmp_path):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client

        msg = MagicMock()
        msg.content = "What does this function do?"
        choice = MagicMock()
        choice.message = msg
        resp = MagicMock()
        resp.choices = [choice]
        mock_client.chat.completions.create.return_value = resp

        code_file = tmp_path / "auth.py"
        code_file.write_text("def login():\n    pass\n", encoding="utf-8")

        runner = CliRunner()
        result = runner.invoke(main, ["-f", str(code_file)], input="/quit\n")

        assert result.exit_code == 0
        assert "What does this function" in result.output

    @patch("rubberduck.client.OpenAI")
    def test_session_multiple_turns(self, mock_openai_cls):
        """Two turns: user answers, duck asks again, then quit."""
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client

        responses = [
            MagicMock(choices=[MagicMock(message=MagicMock(content="What line?"))]),
            MagicMock(choices=[MagicMock(message=MagicMock(content="Can that be null?"))]),
        ]
        mock_client.chat.completions.create.side_effect = responses

        runner = CliRunner()
        result = runner.invoke(
            main, ["my bug"],
            input="line 42\n/quit\n",
        )

        assert result.exit_code == 0
        assert "What line?" in result.output
        assert "Can that be null?" in result.output
        # Summary should have 2 questions
        assert "1." in result.output
        assert "2." in result.output

    @patch("rubberduck.client.OpenAI")
    def test_llm_connection_error_handled(self, mock_openai_cls):
        """If LLM fails, CLI exits gracefully (no traceback)."""
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.side_effect = Exception("connection refused")

        runner = CliRunner()
        result = runner.invoke(main, ["my bug"], input="/quit\n")

        assert result.exit_code == 1
        assert "Failed to connect" in result.output or "Error" in result.output

    @patch("rubberduck.client.OpenAI")
    def test_ctrl_c_during_ask_exits_gracefully(self, mock_openai_cls):
        """KeyboardInterrupt during ask() prints summary without error banner."""
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.side_effect = [
            MagicMock(choices=[MagicMock(message=MagicMock(content="First question?"))]),
            KeyboardInterrupt(),
        ]

        runner = CliRunner()
        result = runner.invoke(main, ["my bug"], input="my answer\n")

        assert result.exit_code == 0
        assert "Interrupted" in result.output
        assert "First question?" in result.output
        assert "Error:" not in result.output


class TestCLIResumeAndSave:
    @patch("rubberduck.client.OpenAI")
    def test_resume_shows_last_question_without_reasking_first(
        self, mock_openai_cls, tmp_path, monkeypatch
    ):
        db = tmp_path / "sessions.db"
        monkeypatch.setattr("rubberduck.session.DEFAULT_DB_PATH", db)

        from rubberduck.session import save_session, load_session

        save_session(
            "auth-bug",
            [
                {"role": "system", "content": "You are rubberduck"},
                {"role": "user", "content": "Context: bug"},
                {"role": "assistant", "content": "Which function mutated it?"},
            ],
            "stoic",
            "fake-model",
            str(db),
        )

        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(
            choices=[MagicMock(message=MagicMock(content="What did check_user return?"))]
        )

        runner = CliRunner()
        result = runner.invoke(main, ["--resume", "auth-bug"], input="check_user\n/quit\n")

        assert result.exit_code == 0
        assert "Which function mutated it?" in result.output
        assert "What did check_user return?" in result.output
        # Only 1 LLM call for the new user answer, NOT another first_question()
        assert mock_client.chat.completions.create.call_count == 1

        updated = load_session("auth-bug", str(db))
        assert updated is not None
        assert updated["messages"][-1]["content"] == "What did check_user return?"

    def test_resume_missing_session_exits_nonzero(self, tmp_path, monkeypatch):
        db = tmp_path / "sessions.db"
        monkeypatch.setattr("rubberduck.session.DEFAULT_DB_PATH", db)

        runner = CliRunner()
        result = runner.invoke(main, ["--resume", "does-not-exist"])

        assert result.exit_code == 1
        assert "Session not found" in result.output


class TestCLIDiffAndExport:
    @patch("rubberduck.client.OpenAI")
    @patch("rubberduck.cli.subprocess.run")
    def test_diff_option_feeds_git_diff(self, mock_run, mock_openai_cls):
        mock_run.return_value = MagicMock(
            returncode=0,
            stdout="diff --git a/app.py b/app.py\n+x = None\n",
            stderr="",
        )
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(
            choices=[MagicMock(message=MagicMock(content="Why set x to None here?"))]
        )

        runner = CliRunner()
        result = runner.invoke(main, ["--diff"], input="/quit\n")

        assert result.exit_code == 0
        assert "Why set x to None here?" in result.output
        sent_messages = mock_client.chat.completions.create.call_args[1]["messages"]
        assert any("diff --git" in m["content"] for m in sent_messages)

    @patch("rubberduck.client.OpenAI")
    @patch("rubberduck.cli.subprocess.run")
    def test_diff_option_empty_exits_cleanly(self, mock_run, mock_openai_cls):
        mock_run.return_value = MagicMock(returncode=0, stdout="", stderr="")

        runner = CliRunner()
        result = runner.invoke(main, ["--diff"])

        assert result.exit_code == 1
        assert "No git diff" in result.output
        mock_openai_cls.return_value.chat.completions.create.assert_not_called()

    @patch("rubberduck.client.OpenAI")
    def test_export_writes_markdown_summary(self, mock_openai_cls, tmp_path):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(
            choices=[MagicMock(message=MagicMock(content="What changed before the crash?"))]
        )

        export_file = tmp_path / "trace.md"
        runner = CliRunner()
        result = runner.invoke(
            main, ["crash on startup", "--export", str(export_file)], input="/quit\n"
        )

        assert result.exit_code == 0
        assert export_file.exists()
        content = export_file.read_text(encoding="utf-8")
        assert "What changed before the crash?" in content
        assert "rubberduck" in content

    @patch("rubberduck.client.OpenAI")
    @patch("rubberduck.cli.subprocess.run")
    def test_diff_passes_utf8_encoding(self, mock_run, mock_openai_cls):
        mock_run.return_value = MagicMock(returncode=0, stdout="diff --git a/a.py b/a.py\n+x=1\n", stderr="")
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(
            choices=[MagicMock(message=MagicMock(content="Why x=1?"))]
        )

        runner = CliRunner()
        result = runner.invoke(main, ["--diff"], input="/quit\n")

        assert result.exit_code == 0
        kwargs = mock_run.call_args.kwargs
        assert kwargs.get("encoding") == "utf-8"
        assert kwargs.get("errors") == "replace"


class TestCLISessionCommandsAndManagement:
    @patch("rubberduck.client.OpenAI")
    def test_tone_switch_mid_session_preserves_history(self, mock_openai_cls, tmp_path, monkeypatch):
        db = tmp_path / "sessions.db"
        monkeypatch.setattr("rubberduck.session.DEFAULT_DB_PATH", db)

        captured_messages = []

        def fake_create(**kwargs):
            captured_messages.append([dict(m) for m in kwargs["messages"]])
            return MagicMock(choices=[MagicMock(message=MagicMock(content="Next question?"))])

        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.side_effect = fake_create

        runner = CliRunner()
        result = runner.invoke(
            main,
            ["initial bug", "--save", "tone-test"],
            input="/tone curious\nmy answer\n/quit\n",
        )

        assert result.exit_code == 0
        assert "Tone switched to: curious" in result.output
        # Second call must still include initial bug context + first question!
        assert len(captured_messages) == 2
        assert any("initial bug" in m["content"] for m in captured_messages[1])
        assert "curious" in captured_messages[1][0]["content"].lower()

        from rubberduck.session import load_session
        saved = load_session("tone-test", str(db))
        assert saved is not None
        assert saved["tone"] == "curious"

    @patch("rubberduck.cli._read_stdin", return_value="")
    @patch("rubberduck.client.OpenAI")
    def test_again_with_no_user_input_does_not_call_llm(self, mock_openai_cls, _mock_stdin):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(
            choices=[MagicMock(message=MagicMock(content="First question?"))]
        )

        runner = CliRunner()
        result = runner.invoke(main, input="/again\n/quit\n")

        assert result.exit_code == 0
        assert mock_client.chat.completions.create.call_count == 1
        assert "Nothing to re-ask" in result.output

    @patch("rubberduck.client.OpenAI")
    def test_again_handles_llm_error_gracefully(self, mock_openai_cls):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.side_effect = [
            MagicMock(choices=[MagicMock(message=MagicMock(content="First question?"))]),
            Exception("network down"),
        ]

        runner = CliRunner()
        result = runner.invoke(main, ["my bug"], input="/again\n")

        assert result.exit_code == 0
        assert "Failed to connect to LLM" in result.output
        assert "Traceback" not in result.output

    @patch("rubberduck.client.OpenAI")
    def test_resume_with_tone_override(self, mock_openai_cls, tmp_path, monkeypatch):
        db = tmp_path / "sessions.db"
        monkeypatch.setattr("rubberduck.session.DEFAULT_DB_PATH", db)

        from rubberduck.session import save_session, load_session
        save_session(
            "s1",
            [
                {"role": "system", "content": get_tone("stoic")["system"]},
                {"role": "user", "content": "bug"},
                {"role": "assistant", "content": "Why?"},
            ],
            "stoic",
            "fake-model",
            str(db),
        )

        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(
            choices=[MagicMock(message=MagicMock(content="Curious follow-up?"))]
        )

        runner = CliRunner()
        result = runner.invoke(main, ["--resume", "s1", "-t", "curious"], input="ans\n/quit\n")

        assert result.exit_code == 0
        assert "Tone: Curious" in result.output
        saved = load_session("s1", str(db))
        assert saved["tone"] == "curious"

    def test_list_and_delete_sessions(self, tmp_path, monkeypatch):
        db = tmp_path / "sessions.db"
        monkeypatch.setattr("rubberduck.session.DEFAULT_DB_PATH", db)

        runner = CliRunner()
        empty_res = runner.invoke(main, ["--list"])
        assert empty_res.exit_code == 0
        assert "No saved sessions" in empty_res.output

        from rubberduck.session import save_session
        save_session("bug-1", [{"role": "system", "content": "s"}], "stoic", "m", str(db))

        list_res = runner.invoke(main, ["--list"])
        assert list_res.exit_code == 0
        assert "bug-1" in list_res.output

        del_res = runner.invoke(main, ["--delete", "bug-1"])
        assert del_res.exit_code == 0
        assert "Deleted session: bug-1" in del_res.output

        del_missing = runner.invoke(main, ["--delete", "bug-1"])
        assert del_missing.exit_code == 0
        assert "Session not found: bug-1" in del_missing.output

    @patch("rubberduck.client.OpenAI")
    def test_history_and_unknown_slash_command(self, mock_openai_cls):
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.return_value = MagicMock(
            choices=[MagicMock(message=MagicMock(content="What failed?"))]
        )

        runner = CliRunner()
        result = runner.invoke(main, ["bug"], input="/history\n/unknown\n/quit\n")

        assert result.exit_code == 0
        assert "Commands: /quit" in result.output
        assert result.output.count("What failed?") >= 2

    @patch("rubberduck.client.OpenAI")
    def test_max_turns_counts_user_answers_accurately(self, mock_openai_cls, monkeypatch):
        monkeypatch.setenv("RUBBERDUCK_MAX_TURNS", "2")
        mock_client = MagicMock()
        mock_openai_cls.return_value = mock_client
        mock_client.chat.completions.create.side_effect = [
            MagicMock(choices=[MagicMock(message=MagicMock(content="Q1?"))]),
            MagicMock(choices=[MagicMock(message=MagicMock(content="Q2?"))]),
            MagicMock(choices=[MagicMock(message=MagicMock(content="Q3?"))]),
        ]

        runner = CliRunner()
        result = runner.invoke(main, ["bug"], input="ans1\nans2\n")

        assert result.exit_code == 0
        assert "Q1?" in result.output
        assert "Q2?" in result.output
        assert "Q3?" in result.output
        assert "Max turns reached" in result.output
        assert mock_client.chat.completions.create.call_count == 3

    def test_empty_save_name_exits_nonzero(self):
        runner = CliRunner()
        result = runner.invoke(main, ["bug", "--save", "   "])
        assert result.exit_code == 1
        assert "cannot be empty" in result.output.lower()
