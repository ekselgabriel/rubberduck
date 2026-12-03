"""CLI entry point — the interactive rubberduck session."""

from __future__ import annotations

import sys
from pathlib import Path

import click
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
    content = p.read_text(encoding="utf-8", errors="replace")
    # Truncate huge files — rubberduck needs the gist, not the whole file
    max_chars = 8000
    if len(content) > max_chars:
        content = content[:max_chars] + f"\n\n... [truncated, {len(content)} chars total]"
    return f"Here's my code (`{path}`):\n```\n{content}\n```"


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


def _run_session(client: DuckClient, context: str, tone_name: str) -> None:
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

    # Get first question
    try:
        first_q = client.first_question()
    except KeyboardInterrupt:
        console.print("\n[dim]Interrupted.[/dim]")
        _print_summary(client)
        return
    except Exception as e:
        console.print(f"[red]Failed to connect to LLM: {e}[/red]")
        console.print("[dim]Check ROUTER_BASE_URL and ROUTER_API_KEY in your .env[/dim]")
        sys.exit(1)

    _print_question(first_q)

    # Interactive loop
    turn = 1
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
                if last_user:
                    # Remove last assistant question, ask again
                    if client.messages and client.messages[-1]["role"] == "assistant":
                        client.messages.pop()
                    question = client.ask("Ask me a different question.")
                    _print_question(question)
                    continue
            elif cmd.startswith("/tone"):
                parts = cmd.split(maxsplit=1)
                if len(parts) < 2 or parts[1] not in ("stoic", "socratic", "curious"):
                    console.print("[dim]Usage: /tone <stoic|socratic|curious>[/dim]")
                    continue
                new_tone = parts[1]
                tone = get_tone(new_tone)
                client.set_system(tone["system"])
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
        except Exception as e:
            console.print(f"[red]Error: {e}[/red]")
            break

    # Exit summary
    _print_summary(client)


@click.command()
@click.argument("input_text", required=False)
@click.option("-f", "--file", "file_path", help="Feed a file as context.")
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
@click.version_option(package_name="rubberduck")
def main(input_text: str | None, file_path: str | None, tone_name: str | None,
         save_name: str | None, resume_name: str | None,
         list_sessions_flag: bool, delete_name: str | None):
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
            console.print(f"[dim]Resumed session: {resume_name}[/dim]")
        else:
            console.print(f"[red]Session not found: {resume_name}[/red]")
            return
    else:
        client.set_system(tone["system"])

    # Gather context: explicit arg > file > stdin (skip if resuming)
    context = ""
    if not resumed:
        if input_text:
            context = f"Context: {input_text}"
        elif file_path:
            context = _read_file(file_path)
        else:
            stdin_data = _read_stdin()
            if stdin_data:
                if "\n" in stdin_data and len(stdin_data) > 200:
                    context = f"Here's something I'm working on:\n```\n{stdin_data}\n```"
                else:
                    context = f"Context: {stdin_data}"

    _run_session(client, context, tone["name"])

    # --save: persist session after exit
    if save_name:
        client.save(save_name)
        console.print(f"[green]Session saved: {save_name}[/green]")


if __name__ == "__main__":
    main()
