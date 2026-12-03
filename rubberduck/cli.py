"""CLI entry point — the interactive rubberduck session."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import click
from openai import AuthenticationError
from rich.console import Console
from rich.markdown import Markdown
from rich.panel import Panel
from rich.rule import Rule

from .client import DuckClient, DuckConfig
from .prompts import get_tone

console = Console()

BANNER = """
[bold yellow]
    ╭─────────────────────────────────────────╮
    │                                         │
    │   🐤  rubberduck                        │
    │                                         │
    │   It won't answer. It only asks.        │
    │   That's the whole point.               │
    │                                         │
    ╰─────────────────────────────────────────╯
[/bold yellow]
"""

HELP_TEXT = """
[dim]
Commands:  type your answer · Enter to send
           /quit   — exit          /history — show questions asked
           /again  — re-ask        /tone <name> — switch tone
[/dim]
"""


def _read_stdin() -> str:
    """Read piped input from stdin (e.g. rubberduck < file.py)."""
    if sys.stdin.isatty():
        return ""
    data = sys.stdin.read().strip()
    return data


def _read_file(path: str) -> str:
    """Read a file and format it as context for rubberduck."""
    p = Path(path)
    if not p.exists():
        console.print(f"[red]File not found: {path}[/red]")
        sys.exit(1)
    if not p.is_file():
        console.print(f"[red]Not a file: {path}[/red]")
        sys.exit(1)
    content = p.read_text(encoding="utf-8", errors="replace")
    # Truncate huge files — rubberduck needs the gist, not the whole file
    max_chars = 8000
    if len(content) > max_chars:
        content = content[:max_chars] + f"\n\n... [truncated, {len(content)} chars total]"
    return f"Here's my code (`{path}`):\n```\n{content}\n```"


def _read_git_diff() -> str:
    """Read unstaged (or staged) git diff as debugging context."""
    for args in (["git", "diff"], ["git", "diff", "--staged"]):
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            console.print(f"[red]Failed to read git diff: {proc.stderr.strip()}[/red]")
            sys.exit(1)
        diff = proc.stdout.strip()
        if diff:
            max_chars = 8000
            if len(diff) > max_chars:
                diff = diff[:max_chars] + f"\n\n... [truncated, {len(diff)} chars total]"
            return f"Here's my recent git diff:\n```diff\n{diff}\n```"
    console.print("[dim]No git diff found (unstaged or staged).[/dim]")
    sys.exit(1)


def _print_llm_error(err: Exception) -> None:
    """Print an actionable error message for LLM failures."""
    if isinstance(err, AuthenticationError):
        console.print(f"[red]Authentication failed: {err}[/red]")
        console.print("[dim]Check ROUTER_API_KEY and ROUTER_BASE_URL in your .env[/dim]")
        return
    console.print(f"[red]Failed to connect to LLM: {err}[/red]")
    console.print("[dim]Check ROUTER_BASE_URL, ROUTER_API_KEY, and RUBBERDUCK_MODEL in your .env[/dim]")


def _export_markdown(client: DuckClient, path: str, tone_name: str) -> None:
    """Export the session question trace to a Markdown file."""
    questions = [m["content"] for m in client.history if m["role"] == "assistant"]
    lines = [
        "# 🐤 rubberduck debugging trace",
        "",
        f"- **Tone:** {tone_name}",
        f"- **Model:** `{client.config.model}`",
        "",
        "## Questions rubberduck asked you",
        "",
    ]
    if questions:
        lines.extend(f"{i}. {q}" for i, q in enumerate(questions, 1))
    else:
        lines.append("_No questions asked._")
    lines.append("")
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines), encoding="utf-8")


def _print_question(question: str) -> None:
    """Print rubberduck's question in a styled panel."""
    console.print()
    console.print(Panel(
        Markdown(question),
        border_style="yellow",
        title="🐤 rubberduck",
        title_align="left",
        padding=(1, 2),
    ))


def _print_summary(client: DuckClient) -> None:
    """Print all questions rubberduck asked during the session."""
    questions = [
        m["content"] for m in client.history
        if m["role"] == "assistant"
    ]
    if not questions:
        console.print("[dim]No questions asked.[/dim]")
        return
    console.print()
    console.print(Rule(title="Questions rubberduck asked you", style="yellow"))
    for i, q in enumerate(questions, 1):
        console.print(f"  [bold yellow]{i}.[/bold yellow] {q}")
    console.print(Rule(style="yellow"))
    console.print()
    console.print("[dim italic]Go test it.[/dim italic]")
    console.print()


def _run_session(
    client: DuckClient, context: str, tone_name: str, resumed: bool = False
) -> None:
    """Run the interactive Socratic loop."""
    console.print(BANNER, style="yellow")
    console.print(f"[dim]Tone: {tone_name}  ·  Model: {client.config.model}[/dim]")
    console.print(f"[dim]Type /quit to exit, /history to see all questions.[/dim]")
    console.print()
    console.print(Rule(style="dim"))
    console.print()

    # Seed context
    if context:
        client.seed(context)

    # Display last question when resuming, or ask first question for a new session
    last_assistant = next(
        (m["content"] for m in reversed(client.messages) if m["role"] == "assistant"),
        None,
    )
    if resumed and last_assistant is not None:
        _print_question(last_assistant)
    else:
        try:
            first_q = client.first_question()
        except KeyboardInterrupt:
            console.print("\n[dim]Interrupted.[/dim]")
            _print_summary(client)
            return
        except Exception as e:
            _print_llm_error(e)
            sys.exit(1)

        _print_question(first_q)

    # Interactive loop (counts user answer turns)
    turn = 0
    while True:
        try:
            console.print()
            user_input = console.input("[bold green]you > [/bold green]").strip()
        except (EOFError, KeyboardInterrupt):
            console.print()
            break

        if not user_input:
            continue

        if user_input.startswith("/"):
            cmd = user_input.lower().strip()
            if cmd in ("/quit", "/q", "/exit"):
                break
            elif cmd == "/history":
                _print_summary(client)
                continue
            elif cmd == "/again":
                # Re-ask last question differently
                last_user = next(
                    (m["content"] for m in reversed(client.messages)
                     if m["role"] == "user"),
                    "",
                )
                if not last_user:
                    console.print("[dim]Nothing to re-ask yet — answer the current question first.[/dim]")
                    continue
                removed = None
                if client.messages and client.messages[-1]["role"] == "assistant":
                    removed = client.messages.pop()
                try:
                    question = client.ask("Ask me a different question.")
                    _print_question(question)
                except KeyboardInterrupt:
                    if removed is not None:
                        client.messages.append(removed)
                    console.print("\n[dim]Interrupted.[/dim]")
                    break
                except Exception as e:
                    if removed is not None:
                        client.messages.append(removed)
                    _print_llm_error(e)
                    break
                continue
            elif cmd.startswith("/tone"):
                parts = cmd.split(maxsplit=1)
                if len(parts) < 2 or parts[1] not in ("stoic", "socratic", "curious"):
                    console.print("[dim]Usage: /tone <stoic|socratic|curious>[/dim]")
                    continue
                new_tone = parts[1]
                tone = get_tone(new_tone)
                client.switch_tone(new_tone, tone["system"])
                console.print(f"[dim]Tone switched to: {new_tone}[/dim]")
                continue
            else:
                console.print("[dim]Commands: /quit · /history · /again · /tone <name>[/dim]")
                continue

        # Normal turn
        try:
            question = client.ask(user_input)
            _print_question(question)
            turn += 1
            if client.config.max_turns > 0 and turn >= client.config.max_turns:
                console.print("\n[dim]Max turns reached. Wrapping up.[/dim]")
                break
        except KeyboardInterrupt:
            console.print("\n[dim]Interrupted.[/dim]")
            break
        except Exception as e:
            _print_llm_error(e)
            break

    # Exit summary
    _print_summary(client)


@click.command()
@click.argument("input_text", required=False)
@click.option("-f", "--file", "file_path", help="Feed a file as context.")
@click.option("--diff", "use_diff", is_flag=True, default=False,
              help="Feed current git diff as context.")
@click.option("-t", "--tone", "tone_name", default=None,
              help="Tone: stoic (default), socratic, curious.")
@click.option("--save", "save_name", default=None,
              help="Save this session to disk under this name when exiting.")
@click.option("--resume", "resume_name", default=None,
              help="Resume a previously saved session by name.")
@click.option("--list", "list_sessions_flag", is_flag=True, default=False,
              help="List all saved sessions.")
@click.option("--delete", "delete_name", default=None,
              help="Delete a saved session by name.")
@click.option("--export", "export_path", default=None,
              help="Export session question trace to a Markdown file on exit.")
@click.version_option(package_name="rubberduck")
def main(input_text: str | None, file_path: str | None, use_diff: bool,
         tone_name: str | None, save_name: str | None, resume_name: str | None,
         list_sessions_flag: bool, delete_name: str | None,
         export_path: str | None):
    """rubberduck — an AI that only asks questions. Never answers.

    \b
    Usage:
        rubberduck                         # start interactive session
        rubberduck "I have a null pointer" # start with a problem
        rubberduck < src/auth.py           # pipe a file
        rubberduck -f src/auth.py          # feed a file
        rubberduck --save auth-bug         # save session on exit
        rubberduck --resume auth-bug       # resume saved session
        rubberduck --list                  # list all saved sessions
        rubberduck --delete auth-bug       # delete a saved session
    """
    # --list: show all sessions and exit
    if list_sessions_flag:
        from .session import list_sessions
        sessions = list_sessions()
        if not sessions:
            console.print("[dim]No saved sessions.[/dim]")
        else:
            console.print()
            console.print(Rule(title="Saved sessions", style="yellow"))
            for s in sessions:
                console.print(
                    f"  [bold yellow]{s['name']}[/bold yellow]  "
                    f"[dim]{s['tone']} · {s['model']} · {s['updated_at'][:16]}[/dim]"
                )
            console.print(Rule(style="yellow"))
            console.print()
        return

    # --delete: delete session and exit
    if delete_name:
        from .session import delete_session
        if delete_session(delete_name):
            console.print(f"[green]Deleted session: {delete_name}[/green]")
        else:
            console.print(f"[red]Session not found: {delete_name}[/red]")
        return

    if save_name is not None and not save_name.strip():
        console.print("[red]Session name cannot be empty.[/red]")
        sys.exit(1)

    config = DuckConfig()
    if tone_name:
        config.tone = tone_name

    tone = get_tone(config.tone)
    client = DuckClient(config)

    # --resume: load saved session
    resumed = False
    if resume_name:
        if client.restore(resume_name):
            resumed = True
            if tone_name:
                override_key = tone_name.strip().lower()
                client.switch_tone(override_key, get_tone(override_key)["system"])
            console.print(f"[dim]Resumed session: {resume_name}[/dim]")
        else:
            console.print(f"[red]Session not found: {resume_name}[/red]")
            sys.exit(1)
    else:
        client.set_system(tone["system"])

    # Gather context: explicit arg > file > diff > stdin (skip if resuming)
    context = ""
    if not resumed:
        if input_text:
            context = f"Context: {input_text}"
        elif file_path:
            context = _read_file(file_path)
        elif use_diff:
            context = _read_git_diff()
        else:
            stdin_data = _read_stdin()
            if stdin_data:
                if "\n" in stdin_data and len(stdin_data) > 200:
                    context = f"Here's something I'm working on:\n```\n{stdin_data}\n```"
                else:
                    context = f"Context: {stdin_data}"

    active_tone = get_tone(client.config.tone)
    _run_session(client, context, active_tone["name"], resumed=resumed)

    # Persist session if --save was passed or an existing session was resumed
    active_tone = get_tone(client.config.tone)
    target_save = save_name or resume_name
    if target_save:
        client.save(target_save)
        console.print(f"[green]Session saved: {target_save}[/green]")

    if export_path:
        _export_markdown(client, export_path, active_tone["name"])
        console.print(f"[green]Session exported: {export_path}[/green]")


if __name__ == "__main__":
    main()
