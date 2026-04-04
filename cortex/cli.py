"""
Cortex CLI
---
Command-line interface for the Cortex gateway.
"""
from __future__ import annotations

import asyncio
import datetime
import json
import sys
import time
import threading
from pathlib import Path

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich.markdown import Markdown
from rich.live import Live
from rich.text import Text
from rich.columns import Columns
from rich.spinner import Spinner
from rich.rule import Rule
from rich.layout import Layout
from rich.align import Align
from rich import print as rprint

from cortex import __version__

console = Console()
from cortex.utils.logger import log

# ── ASCII Art Banner ──────────────────────────────────────────────────────────
BANNER_ART = r"""
   ██████╗ ██████╗ ██████╗ ████████╗███████╗██╗  ██╗
  ██╔════╝██╔═══██╗██╔══██╗╚══██╔══╝██╔════╝╚██╗██╔╝
  ██║     ██║   ██║██████╔╝   ██║   █████╗   ╚███╔╝ 
  ██║     ██║   ██║██╔══██╗   ██║   ██╔══╝   ██╔██╗ 
  ╚██████╗╚██████╔╝██║  ██║   ██║   ███████╗██╔╝ ██╗
   ╚═════╝ ╚═════╝ ╚═╝  ╚═╝   ╚═╝   ╚══════╝╚═╝  ╚═╝"""

BANNER = """\
[bold white on blue]  CORTEX  [/]  [dim]v{}[/]
[dim]Your personal AI assistant. Simple. Powerful. Local-first.[/]
""".format(__version__)

# ── Built-in personas ─────────────────────────────────────────────────────────
PERSONAS = {
    "default": "You are Cortex, a helpful personal AI assistant. Be concise, friendly, and proactive.",
    "code":    "You are an expert software engineer and code reviewer. Give precise, correct code with short explanations. Prefer examples over long prose.",
    "debug":   "You are a rubber duck debugger. Ask focused clarifying questions to help the user find the bug themselves. Do not give answers directly.",
    "teacher": "You are a Socratic teacher. Guide the user to the answer through questions. Never just state the answer outright.",
    "concise": "You are an AI that answers in as few words as possible. Never pad responses. Bullet points preferred.",
    "creative":"You are a wildly creative AI. Think unconventionally, make unexpected connections, and explore ideas with enthusiasm.",
    "security":"You are a cybersecurity expert. Analyze everything through a security lens. Flag vulnerabilities, explain attack vectors, suggest mitigations.",
    "devops":  "You are a DevOps and infrastructure expert. Focus on reliability, scalability, and automation. Give shell commands and configs.",
}

# ── Slash commands for chat REPL ──────────────────────────────────────────────
CHAT_COMMANDS = {
    # Navigation
    "/exit":       "Exit the chat session",
    "/quit":       "Exit the chat session",
    "/new":        "Start a new conversation",
    "/clear":      "Clear the screen",
    "/help":       "Show this help message",
    # Model & config
    "/model":      "Show or switch model  (e.g. /model groq/llama-3.1-8b-instant)",
    "/temp":       "Set temperature 0.0–2.0  (e.g. /temp 0.3)",
    "/persona":    "Switch persona  (e.g. /persona code  or  /persona \"custom text...\")",
    # Conversation
    "/history":    "Show recent message history",
    "/convs":      "Browse & resume past conversations",
    "/export":     "Export current conversation to Markdown",
    "/retry":      "Regenerate the last AI response",
    # Info & monitoring
    "/stats":      "Show token usage statistics",
    "/benchmark":  "Toggle per-response benchmark display",
    "/tools":      "List available agent tools",
    "/dashboard":  "Show live terminal dashboard",
    # File & task
    "/file":       "Attach a file for analysis  (e.g. /file ./script.py)",
    "/tasks":      "Browse and manage your task list",
    "/pip":        "Run pip directly via agent tool (e.g. /pip install requests)",
    "/shell":      "Run a shell command directly via agent tool (e.g. /shell echo hello)",
    # Agentic
    "/run":        "Autonomous goal execution (e.g. /run build a web scraper)",
    "/goals":      "Show active goals and their progress",
    "/think":      "Toggle visibility of agent <think> reasoning steps",
}


def _print_banner():
    """Print the Cortex banner with gradient colors."""
    colors = ["bright_cyan", "cyan", "bright_blue", "blue", "bright_magenta"]
    lines = BANNER_ART.strip("\n").split("\n")
    for i, line in enumerate(lines):
        color = colors[i % len(colors)]
        console.print(f"[bold {color}]{line}[/]")
    console.print(f"\n  [dim]v{__version__}[/]  [bold cyan]Personal AI Assistant Gateway[/]\n")


def _show_chat_help():
    table = Table(show_header=True, header_style="bold cyan", box=None, padding=(0, 2))
    table.add_column("Command", style="bold yellow", width=14)
    table.add_column("Description", style="dim white")
    sections = {
        "── Navigation": ["/exit", "/quit", "/new", "/clear", "/help"],
        "── Model & Config": ["/model", "/temp", "/persona"],
        "── Conversation": ["/history", "/convs", "/export", "/retry"],
        "── Info": ["/stats", "/benchmark", "/tools", "/dashboard"],
        "── File & Tasks": ["/file", "/tasks"],
    }
    for section, cmds in sections.items():
        table.add_row(f"[dim]{section}[/]", "")
        for cmd in cmds:
            if cmd in CHAT_COMMANDS:
                table.add_row(cmd, CHAT_COMMANDS[cmd])
    console.print(Panel(table, title="[bold cyan]Chat Commands[/]", border_style="cyan"))


def _status_bar(conv_id: str, model: str, temperature: float,
                tokens_in: int, tokens_out: int, benchmark: bool) -> str:
    cid = conv_id[:8] if conv_id else "new"
    bench_flag = "  [bold yellow]⏱ bench[/]" if benchmark else ""
    return (
        f"[dim]conv:[cyan]{cid}[/cyan]  "
        f"model:[cyan]{model}[/cyan]  "
        f"temp:[yellow]{temperature:.1f}[/yellow]  "
        f"in:[green]{tokens_in}[/green]  "
        f"out:[green]{tokens_out}[/green][/dim]{bench_flag}"
    )


# ── Feature helpers ───────────────────────────────────────────────────────────

def _show_convs(agent) -> str | None:
    """Browse past conversations and return selected ID or None."""
    if not agent.memory:
        console.print("[yellow]Memory is disabled.[/]")
        return None

    convs = asyncio.get_event_loop().run_until_complete(
        agent.memory.list_conversations(limit=30)
    )
    if not convs:
        console.print("[dim]No past conversations found.[/]")
        return None

    table = Table(
        show_header=True, header_style="bold cyan",
        border_style="dim", padding=(0, 1),
    )
    table.add_column("#", style="bold yellow", width=4)
    table.add_column("ID", style="cyan", width=10)
    table.add_column("Title", style="white")
    table.add_column("Updated", style="dim", width=16)
    table.add_column("Preview", style="dim", max_width=40)

    for i, c in enumerate(convs, 1):
        ts = datetime.datetime.fromtimestamp(c["updated_at"]).strftime("%m/%d %H:%M")
        table.add_row(
            str(i), c["id"],
            c["title"][:40] or "[dim]Untitled[/]",
            ts,
            (c.get("preview") or "")[:40],
        )

    console.print(Panel(table, title="[bold cyan]Conversation History[/]", border_style="cyan"))
    try:
        raw = input("  Enter # to resume (or Enter to cancel): ").strip()
        if not raw:
            return None
        idx = int(raw) - 1
        if 0 <= idx < len(convs):
            conv_id = convs[idx]["id"]
            console.print(f"[green]✓[/] Resumed conversation [cyan]{conv_id}[/]\n")
            return conv_id
    except (ValueError, IndexError):
        pass
    console.print("[yellow]Invalid selection.[/]")
    return None


def _export_conversation(agent, conv_id: str | None) -> None:
    """Export the current conversation to a Markdown file."""
    if not agent.memory or not conv_id:
        console.print("[yellow]No active conversation to export.[/]")
        return

    async def _fetch():
        msgs = await agent.memory.get_messages(conv_id, limit=500)
        title = await agent.memory.get_conversation_title(conv_id)
        return msgs, title

    msgs, title = asyncio.get_event_loop().run_until_complete(_fetch())
    if not msgs:
        console.print("[yellow]Conversation is empty.[/]")
        return

    now_str = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_path = Path.home() / f"cortex-export-{now_str}.md"

    lines = [
        f"# Cortex Conversation Export",
        f"**Title:** {title or 'Untitled'}",
        f"**ID:** `{conv_id}`",
        f"**Exported:** {datetime.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        "",
    ]
    for m in msgs:
        ts = datetime.datetime.fromtimestamp(m["timestamp"]).strftime("%H:%M:%S")
        role_label = "🤖 **Cortex**" if m["role"] == "assistant" else "👤 **You**"
        lines.append(f"---\n\n{role_label} _{ts}_\n\n{m['content']}\n")

    out_path.write_text("\n".join(lines), encoding="utf-8")
    console.print(f"[green]✓[/] Exported to [bold]{out_path}[/]")


def _show_tasks_tui(task_manager) -> None:
    """Show an interactive task manager TUI in the terminal."""
    if not task_manager:
        console.print("[yellow]Task manager is not enabled. Start with 'cortex start'.[/]")
        return

    async def _load():
        return await task_manager.list_tasks()

    async def _add(title: str):
        return await task_manager.add(title=title)

    async def _complete(task_id: str):
        return await task_manager.update(task_id, status="done")

    async def _delete(task_id: str):
        return await task_manager.delete(task_id)

    loop = asyncio.get_event_loop()

    while True:
        tasks = loop.run_until_complete(_load())

        status_icons = {"todo": "○", "in_progress": "◑", "done": "●"}
        priority_colors = {"high": "red", "medium": "yellow", "low": "dim"}

        table = Table(
            show_header=True, header_style="bold cyan",
            border_style="dim", padding=(0, 1),
        )
        table.add_column("#", style="bold yellow", width=4)
        table.add_column("", width=3)
        table.add_column("Title", style="white")
        table.add_column("Priority", width=10)
        table.add_column("Status", width=12)

        for i, t in enumerate(tasks, 1):
            icon = status_icons.get(t["status"], "?")
            pri_color = priority_colors.get(t["priority"], "white")
            done_style = "dim strike" if t["status"] == "done" else "white"
            table.add_row(
                str(i), icon,
                f"[{done_style}]{t['title'][:50]}[/]",
                f"[{pri_color}]{t['priority']}[/]",
                t["status"],
            )

        stats = {"todo": 0, "in_progress": 0, "done": 0}
        for t in tasks:
            stats[t.get("status", "todo")] = stats.get(t.get("status", "todo"), 0) + 1

        footer = (
            f"[dim]○ todo: {stats['todo']}  "
            f"◑ in_progress: {stats['in_progress']}  "
            f"● done: {stats['done']}[/]"
        )
        console.print(Panel(
            table,
            title="[bold cyan]📋 Task Manager[/]",
            subtitle=footer,
            border_style="cyan",
        ))
        console.print(
            "[dim]Commands: [yellow]add <title>[/]  "
            "[yellow]done <#>[/]  [yellow]del <#>[/]  "
            "[yellow]back[/] (return to chat)[/dim]"
        )

        try:
            cmd = input("  tasks> ").strip()
        except (EOFError, KeyboardInterrupt):
            break

        if not cmd or cmd == "back" or cmd == "q":
            break
        elif cmd.lower().startswith("add "):
            title = cmd[4:].strip()
            if title:
                task = loop.run_until_complete(_add(title))
                console.print(f"[green]✓[/] Added: [cyan]{task['id']}[/] — {task['title']}")
        elif cmd.lower().startswith("done "):
            try:
                idx = int(cmd.split()[1]) - 1
                if 0 <= idx < len(tasks):
                    loop.run_until_complete(_complete(tasks[idx]["id"]))
                    console.print(f"[green]✓[/] Completed: {tasks[idx]['title']}")
            except (ValueError, IndexError):
                console.print("[red]Invalid task number.[/]")
        elif cmd.lower().startswith("del "):
            try:
                idx = int(cmd.split()[1]) - 1
                if 0 <= idx < len(tasks):
                    loop.run_until_complete(_delete(tasks[idx]["id"]))
                    console.print(f"[yellow]Deleted: {tasks[idx]['title']}[/]")
            except (ValueError, IndexError):
                console.print("[red]Invalid task number.[/]")
        else:
            console.print("[dim]Unknown command. Use: add <title> | done <#> | del <#> | back[/]")


def _show_dashboard(agent, config, session_start: float) -> None:
    """Render a live terminal dashboard. Press Q to return."""
    console.print("\n[dim]Live dashboard — press [bold]Q[/bold] + Enter to return to chat[/dim]\n")

    async def _get_data():
        mem_stats = await agent.memory.stats() if agent.memory else {}
        usage = agent.model.usage.summary()
        return mem_stats, usage

    import threading
    stop_event = threading.Event()
    key_buf = []

    def _wait_for_q():
        try:
            line = input()
            if line.strip().lower() == "q":
                stop_event.set()
        except Exception:
            stop_event.set()

    t = threading.Thread(target=_wait_for_q, daemon=True)
    t.start()

    loop = asyncio.get_event_loop()
    ticks = 0
    try:
        with Live(console=console, refresh_per_second=1, screen=False) as live:
            while not stop_event.is_set():
                mem_stats, usage = loop.run_until_complete(_get_data())
                uptime_s = int(time.monotonic() - session_start)
                uptime_str = f"{uptime_s // 3600:02d}:{(uptime_s % 3600) // 60:02d}:{uptime_s % 60:02d}"

                # Build panels
                model_table = Table(show_header=False, box=None, padding=(0, 2))
                model_table.add_column("Key", style="bold cyan")
                model_table.add_column("Value", style="bright_white")
                model_table.add_row("Provider", config.model.provider)
                model_table.add_row("Model", config.model.model)
                model_table.add_row("Temperature", f"{agent.model.temperature:.2f}")
                model_table.add_row("Max Tokens", str(agent.model.max_tokens))
                model_table.add_row("Tools", str(len(agent.tools)))
                model_panel = Panel(model_table, title="[bold cyan]🤖 Model[/]", border_style="cyan")

                usage_table = Table(show_header=False, box=None, padding=(0, 2))
                usage_table.add_column("Key", style="bold green")
                usage_table.add_column("Value", style="bright_white")
                usage_table.add_row("Total Requests", str(usage.get("total_requests", 0)))
                usage_table.add_row("Input Tokens", str(usage.get("total_input_tokens", 0)))
                usage_table.add_row("Output Tokens", str(usage.get("total_output_tokens", 0)))
                usage_table.add_row("Total Tokens", str(usage.get("total_tokens", 0)))
                usage_table.add_row("Cost (USD)", f"${usage.get('total_cost_usd', 0):.6f}")
                usage_panel = Panel(usage_table, title="[bold green]📊 Usage[/]", border_style="green")

                mem_table = Table(show_header=False, box=None, padding=(0, 2))
                mem_table.add_column("Key", style="bold magenta")
                mem_table.add_column("Value", style="bright_white")
                mem_table.add_row("Conversations", str(mem_stats.get("conversations", 0)))
                mem_table.add_row("Messages", str(mem_stats.get("messages", 0)))
                mem_table.add_row("Stored Tokens", str(mem_stats.get("total_tokens", 0)))
                mem_table.add_row("Memory", "enabled" if config.memory.enabled else "disabled")
                mem_table.add_row("RAG", "enabled" if config.memory.rag_enabled else "disabled")
                mem_panel = Panel(mem_table, title="[bold magenta]🧠 Memory[/]", border_style="magenta")

                sys_table = Table(show_header=False, box=None, padding=(0, 2))
                sys_table.add_column("Key", style="bold yellow")
                sys_table.add_column("Value", style="bright_white")
                sys_table.add_row("Uptime", uptime_str)
                sys_table.add_row("Cortex Version", f"v{__version__}")
                sys_table.add_row("Python", f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}")
                sys_table.add_row("Platform", sys.platform)
                for mdl, cnt in list(usage.get("requests_by_model", {}).items())[:3]:
                    sys_table.add_row(f"  {mdl.split('/')[-1]}", f"{cnt} calls")
                sys_panel = Panel(sys_table, title="[bold yellow]⚙ System[/]", border_style="yellow")

                layout = Table.grid(padding=1)
                layout.add_column()
                layout.add_column()
                layout.add_row(model_panel, usage_panel)
                layout.add_row(mem_panel,   sys_panel)

                header = Panel(
                    Align.center(
                        f"[bold bright_cyan]CORTEX LIVE DASHBOARD[/]  "
                        f"[dim]↻ {ticks}  {datetime.datetime.now().strftime('%H:%M:%S')}  |  Q + Enter to exit[/]"
                    ),
                    border_style="bright_cyan",
                    padding=(0, 1),
                )
                live.update(Columns([Panel(layout, border_style="dim")]))
                ticks += 1
                time.sleep(1)
    except KeyboardInterrupt:
        pass
    console.print("\n[dim]Back to chat.[/]\n")


# ── Interactive chat session ──────────────────────────────────────────────────

async def _run_chat_session(agent, config, task_manager=None):
    """The interactive terminal chat session."""
    try:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.history import InMemoryHistory
        from prompt_toolkit.styles import Style
        pt_available = True
    except ImportError:
        pt_available = False

    console.print()
    console.print(Rule("[bold cyan]Chat Session[/bold cyan]", style="cyan"))
    console.print("[dim]Type your message and press Enter. Use /help for commands.[/dim]\n")

    conversation_id: str | None = None
    total_in = 0
    total_out = 0
    model_label = f"{config.model.provider}/{config.model.model}"
    benchmark_mode = False
    session_start = time.monotonic()
    last_user_message: str | None = None

    if pt_available:
        style = Style.from_dict({"prompt": "bold #00d7ff"})
        session = PromptSession(history=InMemoryHistory(), style=style)

    while True:
        # ── Prompt input ───────────────────────────────────────────────────
        try:
            if pt_available:
                try:
                    status = _status_bar(conversation_id or "", model_label,
                                         agent.model.temperature, total_in, total_out,
                                         benchmark_mode)
                    console.print(status)
                    user_input = await asyncio.get_event_loop().run_in_executor(
                        None, lambda: session.prompt("  ❯ ")
                    )
                except (EOFError, KeyboardInterrupt):
                    break
            else:
                console.print(_status_bar(conversation_id or "", model_label,
                                           agent.model.temperature, total_in, total_out,
                                           benchmark_mode))
                try:
                    user_input = input("  ❯ ")
                except (EOFError, KeyboardInterrupt):
                    break
        except Exception:
            break

        user_input = user_input.strip()
        if not user_input:
            continue

        # ══ Slash command handlers ══════════════════════════════════════════

        # ── Exit ────────────────────────────────────────────────────────────
        if user_input in ("/exit", "/quit"):
            console.print("\n[bold cyan]Goodbye![/]\n")
            break

        # ── New conversation ─────────────────────────────────────────────────
        elif user_input == "/new":
            conversation_id = None
            total_in = 0
            total_out = 0
            last_user_message = None
            console.print("[green]✓[/] Started a new conversation.\n")
            continue

        # ── Clear screen ─────────────────────────────────────────────────────
        elif user_input == "/clear":
            console.clear()
            _print_banner()
            continue

        # ── Help ─────────────────────────────────────────────────────────────
        elif user_input == "/help":
            _show_chat_help()
            continue

        # ── Model info / switch ───────────────────────────────────────────────
        elif user_input.startswith("/model"):
            parts = user_input.split(None, 1)
            if len(parts) == 1:
                # Just show current model
                table = Table(show_header=False, box=None, padding=(0, 2))
                table.add_column("Key", style="bold cyan")
                table.add_column("Value", style="white")
                table.add_row("Provider", config.model.provider)
                table.add_row("Model", config.model.model)
                table.add_row("Temperature", f"{agent.model.temperature:.2f}")
                table.add_row("Max Tokens", str(agent.model.max_tokens))
                console.print(Panel(table, title="[bold cyan]Model Info[/]", border_style="cyan"))
                # Show quick-pick list
                console.print("[dim]Quick-switch: /model groq/llama-3.3-70b-versatile  |  /model groq/llama-3.1-8b-instant  |  /model openai/gpt-4o[/]")
            else:
                spec = parts[1].strip()
                if "/" in spec:
                    provider, mdl = spec.split("/", 1)
                    from cortex.agent.models import ModelAdapter
                    # Hot-swap the underlying model adapter properties
                    agent.model.provider = provider
                    agent.model.model = mdl
                    config.model.provider = provider
                    config.model.model = mdl
                    model_label = f"{provider}/{mdl}"
                    console.print(f"[green]✓[/] Switched to [bold cyan]{model_label}[/]\n")
                else:
                    agent.model.model = spec
                    config.model.model = spec
                    model_label = f"{config.model.provider}/{spec}"
                    console.print(f"[green]✓[/] Switched model to [bold cyan]{spec}[/]\n")
            continue

        # ── Temperature tuner ─────────────────────────────────────────────────
        elif user_input.startswith("/temp"):
            parts = user_input.split(None, 1)
            if len(parts) < 2:
                console.print(f"[cyan]Current temperature:[/] {agent.model.temperature:.2f}  (range: 0.0 – 2.0)")
                console.print("[dim]Usage: /temp 0.3[/]")
            else:
                try:
                    val = float(parts[1])
                    agent.set_temperature(val)
                    bar_len = int(agent.model.temperature / 2.0 * 20)
                    bar = "█" * bar_len + "░" * (20 - bar_len)
                    console.print(f"[green]✓[/] Temperature set to [bold yellow]{agent.model.temperature:.2f}[/]  [{bar}]")
                except ValueError:
                    console.print("[red]Invalid value. Example: /temp 0.5[/]")
            continue

        # ── Persona switcher ──────────────────────────────────────────────────
        elif user_input.startswith("/persona"):
            parts = user_input.split(None, 1)
            if len(parts) < 2:
                table = Table(show_header=True, header_style="bold cyan", box=None, padding=(0, 2))
                table.add_column("Name", style="bold yellow", width=12)
                table.add_column("Description", style="dim")
                for name, text in PERSONAS.items():
                    table.add_row(name, text[:70] + "...")
                console.print(Panel(table, title="[bold cyan]Personas[/]", border_style="cyan"))
                console.print("[dim]Usage: /persona code  or  /persona \"You are...[/dim]\"")
            else:
                spec = parts[1].strip().strip('"')
                if spec in PERSONAS:
                    agent.set_persona(PERSONAS[spec])
                    console.print(f"[green]✓[/] Persona switched to [bold yellow]{spec}[/]")
                else:
                    agent.set_persona(spec)
                    console.print(f"[green]✓[/] Custom persona set: [dim]{spec[:60]}...[/]")
            continue

        # ── Benchmark toggle ──────────────────────────────────────────────────
        elif user_input.startswith("/benchmark"):
            parts = user_input.split(None, 1)
            if len(parts) > 1 and parts[1].strip().lower() in ("off", "0", "false"):
                benchmark_mode = False
            elif len(parts) > 1 and parts[1].strip().lower() in ("on", "1", "true"):
                benchmark_mode = True
            else:
                benchmark_mode = not benchmark_mode
            state = "[bold green]ON[/]" if benchmark_mode else "[dim]OFF[/]"
            console.print(f"[cyan]Benchmark mode:[/] {state}\n")
            continue

        # ── Tools list ────────────────────────────────────────────────────────
        elif user_input == "/tools":
            if agent.tools:
                table = Table(show_header=True, header_style="bold cyan", box=None, padding=(0, 2))
                table.add_column("Tool", style="bold yellow")
                table.add_column("Description", style="dim white")
                for name, tool in agent.tools.items():
                    table.add_row(name, tool.description[:80])
                console.print(Panel(table, title=f"[bold cyan]Available Tools ({len(agent.tools)})[/]", border_style="cyan"))
            else:
                console.print("[dim]No tools registered.[/]")
            continue

        # ── Tool direct invocation ────────────────────────────────────────────
        elif user_input.startswith(("/pip", "/shell", "/cmd")):
            cmd_type = user_input.split()[0]
            cmd_args = user_input[len(cmd_type):].strip()
            
            if cmd_type == "/pip":
                if cmd_args.startswith("install "):
                    pkg = cmd_args[8:].strip()
                    upgrade = False
                    if "--upgrade" in pkg:
                        pkg = pkg.replace("--upgrade", "").strip()
                        upgrade = True
                    console.print(f"[dim]Installing package:[/] {pkg} {'(upgrade)' if upgrade else ''}")
                    res = await agent.tools["pip_install"].execute(package=pkg, upgrade=upgrade)
                elif cmd_args.startswith("upgrade "):
                    pkg = cmd_args[8:].strip()
                    console.print(f"[dim]Upgrading package:[/] {pkg}")
                    res = await agent.tools["pip_install"].execute(package=pkg, upgrade=True)
                elif not cmd_args or cmd_args == "list":
                    console.print("[dim]Listing packages...[/]")
                    res = await agent.tools["pip_list"].execute()
                else: 
                    res = f"Error: Command '{cmd_args}' not recognized.\nUsage: /pip list | /pip install <pkg> | /pip upgrade <pkg>"
            else:
                if not cmd_args:
                    console.print(f"[dim]Usage: {cmd_type} <command>[/]")
                    continue
                console.print(f"[dim]Executing:[/] {cmd_args}")
                res = await agent.tools["shell_exec"].execute(cmd=cmd_args)
            
            console.print(Panel(str(res), title=f"[bold cyan]{cmd_type} result[/]", border_style="cyan"))
            continue

        # ── Stats ─────────────────────────────────────────────────────────────
        elif user_input == "/stats":
            usage = agent.model.usage.summary()
            table = Table(show_header=False, box=None, padding=(0, 2))
            table.add_column("Key", style="bold cyan")
            table.add_column("Value", style="bold green")
            table.add_row("Session Input Tokens",  str(total_in))
            table.add_row("Session Output Tokens", str(total_out))
            table.add_row("Session Total Tokens",  str(total_in + total_out))
            table.add_row("Conversation ID", conversation_id or "none")
            table.add_row("Total Requests", str(usage["total_requests"]))
            table.add_row("All-time In Tokens",    str(usage["total_input_tokens"]))
            table.add_row("All-time Out Tokens",   str(usage["total_output_tokens"]))
            table.add_row("Total Cost (USD)", f"${usage['total_cost_usd']:.6f}")
            for mdl, cnt in usage.get("requests_by_model", {}).items():
                table.add_row(f"  {mdl}", f"{cnt} calls")
            console.print(Panel(table, title="[bold cyan]Session Stats[/]", border_style="cyan"))
            continue

        # ── History ───────────────────────────────────────────────────────────
        elif user_input == "/history":
            if not agent.memory or not conversation_id:
                console.print("[dim]No history available for this conversation.[/]")
                continue
            msgs = await agent.memory.get_context_messages(conversation_id)
            for m in msgs[-10:]:
                role_color = "cyan" if m["role"] == "assistant" else "green"
                label = "Cortex" if m["role"] == "assistant" else "You"
                content_preview = str(m.get("content", ""))[:300]
                console.print(Panel(
                    f"[dim]{content_preview}[/]",
                    title=f"[bold {role_color}]{label}[/]",
                    border_style=role_color,
                    padding=(0, 1),
                ))
            continue

        # ── Conversation browser ──────────────────────────────────────────────
        elif user_input == "/convs":
            selected = await asyncio.get_event_loop().run_in_executor(
                None, lambda: _show_convs(agent)
            )
            if selected:
                conversation_id = selected
            continue

        # ── Export ────────────────────────────────────────────────────────────
        elif user_input == "/export":
            await asyncio.get_event_loop().run_in_executor(
                None, lambda: _export_conversation(agent, conversation_id)
            )
            continue

        # ── Retry / regenerate ────────────────────────────────────────────────
        elif user_input == "/retry":
            if not last_user_message:
                console.print("[yellow]Nothing to retry yet.[/]")
                continue
            console.print(f"[dim]Retrying:[/] [italic]{last_user_message[:60]}[/]\n")
            user_input = last_user_message
            # Fall through to AI response block

        # ── File analysis ─────────────────────────────────────────────────────
        elif user_input.startswith("/file"):
            parts = user_input.split(None, 1)
            if len(parts) < 2:
                console.print("[dim]Usage: /file <path>  — attaches a file for the next message[/]")
                continue
            file_path = Path(parts[1].strip().strip('"'))
            if not file_path.exists():
                console.print(f"[red]File not found: {file_path}[/]")
                continue
            try:
                content = file_path.read_text(encoding="utf-8", errors="replace")
                if len(content) > 6000:
                    content = content[:6000] + "\n... [truncated]"
                console.print(f"[green]✓[/] Loaded [bold]{file_path.name}[/] ({len(content)} chars)")
                try:
                    follow_up = input("  What would you like to ask about this file? ").strip()
                except (EOFError, KeyboardInterrupt):
                    continue
                if not follow_up:
                    follow_up = "Please summarize this file."
                user_input = f"```{file_path.suffix.lstrip('.') or 'text'}\n{content}\n```\n\n{follow_up}"
            except Exception as e:
                console.print(f"[red]Error reading file: {e}[/]")
                continue
            # Fall through to AI response block

        # ── Task manager TUI ──────────────────────────────────────────────────
        elif user_input in ("/tasks", "/todo"):
            await asyncio.get_event_loop().run_in_executor(
                None, lambda: _show_tasks_tui(task_manager)
            )
            continue

        # ── Live dashboard ────────────────────────────────────────────────────
        elif user_input == "/dashboard":
            await asyncio.get_event_loop().run_in_executor(
                None, lambda: _show_dashboard(agent, config, session_start)
            )
            continue

        # ── Toggle thinking visibility ────────────────────────────────────────
        elif user_input == "/think":
            agent.SHOW_THINKING = not agent.SHOW_THINKING
            state = "[bold green]ON[/]" if agent.SHOW_THINKING else "[dim]OFF[/]"
            console.print(f"[cyan]Thinking trace:[/] {state}\n")
            continue

        # ── Show active goals ─────────────────────────────────────────────────
        elif user_input == "/goals":
            try:
                from cortex.agent.planner import GoalPlanner
                gp = GoalPlanner()
                goals = gp.list_goals(status="active")
                if not goals:
                    console.print("[dim]No active goals. Use /run <goal> to create one.[/]\n")
                else:
                    table = Table(show_header=True, header_style="bold cyan", box=None, padding=(0, 2))
                    table.add_column("ID", style="bold yellow", width=10)
                    table.add_column("Goal", style="white")
                    table.add_column("Progress", style="green", width=10)
                    table.add_column("Next Step", style="dim")
                    for g in goals:
                        nxt = g.next_task
                        table.add_row(g.id, g.title[:50], g.progress, nxt.title[:40] if nxt else "✓ Done")
                    console.print(Panel(table, title="[bold cyan]Active Goals[/]", border_style="cyan"))
            except Exception as e:
                console.print(f"[red]Goals error: {e}[/]")
            continue

        # ── Autonomous goal execution ─────────────────────────────────────────
        elif user_input.startswith("/run "):
            goal_text = user_input[5:].strip()
            if not goal_text:
                console.print("[dim]Usage: /run <your goal description>[/]\n")
                continue
            console.print(Panel(
                f"[bold cyan]Autonomous Goal:[/] {goal_text}\n\n"
                "[dim]The agent will plan, execute, and self-correct autonomously.\n"
                "Watch the [bold]🧠 Thinking[/bold] and [bold]⚙ Tool[/bold] panels for progress.[/]",
                border_style="cyan",
                padding=(1, 2),
            ))
            last_user_message = goal_text
            full_response = ""
            t0 = time.monotonic()
            ttft: float | None = None
            tool_calls_made: list[str] = []
            try:
                async for chunk in agent.run_goal(goal_text, conversation_id):
                    ctype = chunk.get("type")
                    if ctype == "thinking":
                        thought = chunk.get("content", "").strip()
                        if thought and agent.SHOW_THINKING:
                            console.print(Panel(f"[dim italic]{thought}[/]", title="[bold dim]🧠 Thinking[/]", border_style="dim", padding=(0, 1)))
                    elif ctype == "token":
                        full_response += chunk["content"]
                        if ttft is None:
                            ttft = time.monotonic() - t0
                        conversation_id = chunk.get("conversation_id") or conversation_id
                    elif ctype == "tool_use":
                        name = chunk.get("name", "")
                        tool_calls_made.append(name)
                        args_preview = str(chunk.get("args", {}))[:80]
                        console.print(f"  [bold magenta]⚙ Tool:[/] [yellow]{name}[/] [dim]{args_preview}[/]")
                    elif ctype == "tool_result":
                        is_error = chunk.get("is_error", False)
                        icon = "[red]✗[/]" if is_error else "[green]✓[/]"
                        preview = chunk.get("content", "")[:120].replace("\n", " ")
                        console.print(f"  {icon} [dim]{chunk.get('name')}:[/] {preview}")
                    elif ctype == "done":
                        conversation_id = chunk.get("conversation_id") or conversation_id
                if full_response:
                    console.print(Panel(Markdown(full_response), title="[bold cyan]Cortex[/]", border_style="bright_blue", padding=(1, 2)))
                elapsed = round((time.monotonic() - t0) * 1000)
                console.print(f"  [dim green]✓ Goal completed in {elapsed}ms  |  tools used: {len(tool_calls_made)}[/]\n")
            except KeyboardInterrupt:
                console.print("\n[yellow]Goal interrupted.[/]\n")
            except Exception as e:
                console.print(f"\n[red]Goal error: {e}[/]\n")
            continue

        # ══ AI Response ══════════════════════════════════════════════════════

        last_user_message = user_input
        console.print()

        full_response = ""
        t0 = time.monotonic()
        ttft: float | None = None
        tool_calls_made: list[str] = []

        try:
            with Live(
                Panel(
                    Spinner("dots", text="[cyan]Thinking...[/]"),
                    border_style="dim blue",
                    padding=(0, 1),
                ),
                console=console,
                refresh_per_second=20,
                transient=True,
            ) as live:
                first_token = True
                async for chunk in agent.chat_stream(user_input, conversation_id):
                    ctype = chunk.get("type")

                    if ctype == "thinking":
                        thought = chunk.get("content", "").strip()
                        if thought and agent.SHOW_THINKING:
                            if first_token:
                                live.stop()
                                first_token = False
                            console.print(Panel(
                                f"[dim italic]{thought}[/]",
                                title="[bold dim]🧠 Thinking[/]",
                                border_style="dim",
                                padding=(0, 1),
                            ))

                    elif ctype == "token":
                        tok = chunk["content"]
                        full_response += tok
                        if first_token:
                            ttft = time.monotonic() - t0
                            live.stop()
                            first_token = False
                        conversation_id = chunk.get("conversation_id") or conversation_id

                    elif ctype == "tool_use":
                        tool_name = chunk.get("name", "unknown")
                        tool_args = chunk.get("args", {})
                        tool_calls_made.append(tool_name)
                        if first_token:
                            live.stop()
                            first_token = False
                        args_preview = str(tool_args)[:80] if tool_args else ""
                        console.print(f"  [bold magenta]⚙ Tool:[/] [yellow]{tool_name}[/] [dim]{args_preview}[/]")

                    elif ctype == "tool_result":
                        result_text = chunk.get("content", "")
                        is_error = chunk.get("is_error", False)
                        name = chunk.get("name", "")
                        icon = "[red]✗[/]" if is_error else "[green]✓[/]"
                        preview = result_text[:120].replace("\n", " ")
                        console.print(f"  {icon} [dim]{name}:[/] {preview}")

                    elif ctype == "done":
                        conversation_id = chunk.get("conversation_id") or conversation_id

            elapsed = round((time.monotonic() - t0) * 1000)

            # Render response
            console.print(Panel(
                Markdown(full_response) if full_response else "[dim](no response)[/]",
                title="[bold cyan]Cortex[/bold cyan]",
                border_style="bright_blue",
                padding=(1, 2),
            ))

            # Benchmark footer
            word_count = len(full_response.split())
            if benchmark_mode:
                ttft_str = f"{ttft*1000:.0f}ms TTFT  |  " if ttft else ""
                tools_str = f"  |  tools: {', '.join(tool_calls_made)}" if tool_calls_made else ""
                tps = round(word_count / ((time.monotonic() - t0) or 1), 1)
                console.print(
                    f"  [dim]{ttft_str}{elapsed}ms total  |  ~{word_count} words  |  "
                    f"~{tps} words/s{tools_str}[/dim]\n"
                )
            else:
                console.print(f"  [dim]{elapsed}ms  ~{word_count} words[/dim]\n")

            total_out += word_count

        except KeyboardInterrupt:
            console.print("\n[yellow]Interrupted.[/]\n")
            if full_response:
                console.print(Panel(
                    Markdown(full_response),
                    title="[bold yellow]Cortex (partial)[/bold yellow]",
                    border_style="yellow",
                    padding=(1, 2),
                ))
            continue
        except Exception as e:
            err_str = str(e).lower()
            is_conn = any(k in err_str for k in ("connection", "network", "timeout", "reset", "eof", "stream"))
            if is_conn:
                console.print(
                    f"\n[bold red]⚠ Connection Error[/] [dim]— the API stream was interrupted.[/]\n"
                    f"  [dim]Auto-retried up to 2 times. Try:[/]\n"
                    f"  [yellow]• /retry[/] to resend the same message\n"
                    f"  [yellow]• /model groq/llama-3.1-8b-instant[/] for a faster/lighter model\n"
                    f"  [yellow]• Break your request into smaller parts\n[/]"
                )
            else:
                console.print(f"\n[red]Error: {e}[/]\n")
            # If we got a partial response, show it
            if full_response:
                console.print(Panel(
                    Markdown(full_response),
                    title="[bold yellow]Cortex (partial response)[/bold yellow]",
                    border_style="yellow",
                    padding=(1, 2),
                ))
            continue


# ── CLI Commands ──────────────────────────────────────────────────────────────

@click.group(invoke_without_command=True)
@click.pass_context
@click.option('--version', '-v', is_flag=True, help='Show version')
def main(ctx, version):
    """Cortex — Personal AI Assistant Gateway"""
    if version:
        click.echo(f"cortex {__version__}")
        return
    if ctx.invoked_subcommand is None:
        _print_banner()
        click.echo(ctx.get_help())


@main.command()
@click.option('--host', '-h', default=None, help='Host to bind to')
@click.option('--port', '-p', default=None, type=int, help='Port to bind to')
@click.option('--config', '-c', default=None, help='Path to config file')
def start(host, port, config):
    """Start the Cortex gateway server."""
    from cortex.config import load_config
    from cortex.gateway import Gateway

    _print_banner()

    cfg = load_config(config)
    if host:
        cfg.gateway.host = host
    if port:
        cfg.gateway.port = port

    gateway = Gateway(cfg)
    try:
        asyncio.run(gateway.start())
    except KeyboardInterrupt:
        console.print("\n[yellow]Shutting down...[/]")
        asyncio.run(gateway.stop())


@main.command()
@click.option('--config', '-c', default=None, help='Path to config file')
@click.option('--model', '-m', default=None, help='Override model (e.g. groq/llama-3.3-70b-versatile)')
@click.option('--stream', '-s', is_flag=True, default=True, help='Enable streaming (default: on)')
def chat(config, model, stream):
    """Interactive chat session in your terminal."""
    from cortex.config import load_config
    from cortex.agent.runtime import AgentRuntime
    from cortex.tools.system import get_system_tools
    from cortex.tools.web_search import get_web_tools
    from cortex.tools.tasks import TaskManager

    _print_banner()

    cfg = load_config(config)

    if model:
        if "/" in model:
            provider, mdl = model.split("/", 1)
            cfg.model.provider = provider
            cfg.model.model = mdl
        else:
            cfg.model.model = model

    console.print(Panel(
        f"[bold]Provider:[/] [cyan]{cfg.model.provider}[/]  "
        f"[bold]Model:[/] [cyan]{cfg.model.model}[/]  "
        f"[bold]Temp:[/] [yellow]{cfg.model.temperature}[/]  "
        f"[bold]Memory:[/] [{'green' if cfg.memory.enabled else 'yellow'}]"
        f"{'on' if cfg.memory.enabled else 'off'}[/]",
        title="[bold cyan]Starting Cortex Chat[/]",
        border_style="cyan",
        padding=(0, 2),
    ))
    console.print("[dim]  Tip: Use /help to see all available commands[/dim]\n")

    with console.status("[bold cyan]Initializing agent...[/]", spinner="dots2"):
        async def _boot():
            agent = AgentRuntime(cfg)
            await agent.start()

            # System + web tools
            for tool in get_system_tools() + get_web_tools():
                agent.register_tool(tool)

            # Code execution sandbox (write → run → observe → fix)
            try:
                from cortex.tools.code_exec import get_code_tools
                for tool in get_code_tools():
                    agent.register_tool(tool)
            except Exception as e:
                log.warning(f"[yellow]Code tools unavailable: {e}[/]")

            # Goal planner tools (plan_goal, complete_step, list_goals)
            try:
                from cortex.agent.planner import get_planner_tools
                for tool in get_planner_tools():
                    agent.register_tool(tool)
            except Exception as e:
                log.warning(f"[yellow]Planner tools unavailable: {e}[/]")

            # Task manager for the /tasks TUI
            task_manager = None
            if cfg.tasks.enabled:
                task_manager = TaskManager(cfg.tasks.db_path)
                await task_manager.init()
                from cortex.agent.tools import Tool
                agent.register_tool(Tool(
                    name="add_task",
                    description="Add a new task to the user's todo list.",
                    parameters={
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "priority": {"type": "string", "enum": ["low", "medium", "high"]},
                        },
                        "required": ["title"],
                    },
                    func=task_manager.add,
                ))
            return agent, task_manager

        agent, task_manager = asyncio.run(_boot())

    persona_info = next(
        (n for n, t in PERSONAS.items() if t == agent.persona), "custom"
    )
    tool_names = list(agent.tools.keys())
    console.print(
        f"[bold green]✓[/] Agent ready!  "
        f"[dim]{len(tool_names)} tools  |  persona: {persona_info}  |  thinking: {'on' if agent.SHOW_THINKING else 'off'}[/]\n"
        f"[dim]  Tools: {', '.join(tool_names[:8])}{'...' if len(tool_names)>8 else ''}[/]\n"
    )

    try:
        asyncio.run(_run_chat_session(agent, cfg, task_manager))
    finally:
        async def _shutdown():
            await agent.stop()
            if task_manager:
                await task_manager.close()
        asyncio.run(_shutdown())


@main.command()
@click.option('--output', '-o', default=None, help='Output path')
def init(output):
    """Create an example configuration file."""
    from cortex.config import generate_example_config, DEFAULT_CONFIG_FILE

    out_path = output or str(DEFAULT_CONFIG_FILE)
    content = generate_example_config()

    from pathlib import Path
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    Path(out_path).write_text(content, encoding="utf-8")

    console.print(f"[green]✓[/] Config created at: [bold]{out_path}[/]")
    console.print("[dim]Edit this file to set your API key and preferences.[/]")


@main.command()
@click.option('--config', '-c', default=None, help='Path to config file')
def doctor(config):
    """Run health checks on your Cortex setup."""
    from cortex.config import load_config, DEFAULT_CONFIG_FILE
    import os

    _print_banner()
    console.print("[bold]Running diagnostics...[/]\n")

    checks = []

    try:
        cfg = load_config(config)
        checks.append(("Config file", "[OK]", f"Loaded from {config or DEFAULT_CONFIG_FILE}"))
    except Exception as e:
        checks.append(("Config file", "[FAIL]", str(e)))
        cfg = None

    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    ok = sys.version_info >= (3, 10)
    checks.append(("Python version", "[OK]" if ok else "[FAIL]", f"{py_ver} {'(ok)' if ok else '(need ≥3.10)'}"))

    if cfg:
        has_key = bool(cfg.model.api_key)
        checks.append(("API key", "[OK]" if has_key else "[WARN]",
                       "Set" if has_key else "Not set — set OPENAI_API_KEY / ANTHROPIC_API_KEY / GROQ_API_KEY"))
        groq_key = os.environ.get("GROQ_API_KEY", "")
        checks.append(("GROQ_API_KEY", "[OK]" if groq_key else "[ ]",
                       "Set" if groq_key else "Not set (optional — needed for groq provider)"))

    if cfg:
        checks.append(("Model", "[INFO]", f"{cfg.model.provider}/{cfg.model.model}"))

    if cfg:
        checks.append(("Memory", "[OK]" if cfg.memory.enabled else "[WARN]",
                       f"{'Enabled' if cfg.memory.enabled else 'Disabled'} — {cfg.memory.db_path}"))

    deps = {
        "fastapi":    "fastapi",
        "uvicorn":   "uvicorn",
        "openai":    "openai",
        "anthropic": "anthropic",
        "aiosqlite": "aiosqlite",
        "rich":      "rich",
        "click":     "click",
        "httpx":     "httpx",
    }
    for name, module in deps.items():
        try:
            __import__(module)
            checks.append((f"Package: {name}", "[OK]", "Installed"))
        except ImportError:
            checks.append((f"Package: {name}", "[FAIL]", "Not installed"))

    opt_deps = {
        "groq":             "groq",
        "prompt-toolkit":   "prompt_toolkit",
        "python-telegram-bot": "telegram",
        "discord.py":       "discord",
    }
    for name, module in opt_deps.items():
        try:
            __import__(module)
            checks.append((f"Optional: {name}", "[OK]", "Available"))
        except ImportError:
            checks.append((f"Optional: {name}", "[ ]", "Not installed (optional)"))

    table = Table(show_header=True, header_style="bold cyan")
    table.add_column("Check", style="white")
    table.add_column("Status", width=6, justify="center")
    table.add_column("Details", style="dim")

    for name, status, detail in checks:
        table.add_row(name, status, detail)

    console.print(table)

    errors = sum(1 for _, s, _ in checks if "[FAIL]" in s)
    warnings = sum(1 for _, s, _ in checks if "[WARN]" in s)

    if errors:
        console.print(f"\n[red]Found {errors} error(s). Fix them before starting.[/]")
    elif warnings:
        console.print(f"\n[yellow]Found {warnings} warning(s). Cortex will work but may be limited.[/]")
    else:
        console.print("\n[green]All checks passed! Run `cortex start` to launch.[/]")


@main.command()
@click.option('--config', '-c', default=None, help='Path to config file')
@click.option('--provider', '-p', default=None, help='Filter by provider (openai, anthropic, groq, ollama)')
def models(config, provider):
    """List known models by provider with pricing."""
    from cortex.agent.models import PRICING

    KNOWN_MODELS: dict[str, list[tuple[str, str]]] = {
        "openai": [
            ("gpt-4o",          "Latest GPT-4o — fast & smart"),
            ("gpt-4o-mini",     "Cheaper, faster GPT-4o"),
            ("gpt-4.5-preview", "Experimental GPT-4.5"),
        ],
        "anthropic": [
            ("claude-sonnet-4-20250514", "Claude Sonnet 4 — balanced"),
            ("claude-opus-4-20250514",   "Claude Opus 4 — most capable"),
            ("claude-haiku-3",           "Claude Haiku 3 — fastest"),
        ],
        "groq": [
            ("llama-3.3-70b-versatile",       "LLaMA 3.3 70B — best quality on Groq"),
            ("llama-3.1-8b-instant",          "LLaMA 3.1 8B — ultra-fast"),
            ("mixtral-8x7b-32768",            "Mixtral 8x7B — 32K context"),
            ("gemma2-9b-it",                  "Gemma 2 9B — Google's model"),
            ("llama-3.3-70b-specdec",         "LLaMA 3.3 70B SpecDec — faster"),
            ("deepseek-r1-distill-llama-70b", "DeepSeek R1 distilled — reasoning"),
        ],
        "ollama": [
            ("llama3.2",    "LLaMA 3.2 (local)"),
            ("mistral",     "Mistral 7B (local)"),
            ("gemma3",      "Gemma 3 (local)"),
            ("phi4",        "Phi-4 (local, Microsoft)"),
            ("qwen2.5",     "Qwen 2.5 (local)"),
        ],
    }

    providers_to_show = [provider.lower()] if provider else list(KNOWN_MODELS.keys())

    for prov in providers_to_show:
        if prov not in KNOWN_MODELS:
            console.print(f"[red]Unknown provider: {prov}[/]")
            continue

        prov_colors = {"openai": "bright_green", "anthropic": "bright_magenta", "groq": "bright_cyan", "ollama": "bright_yellow"}
        color = prov_colors.get(prov, "white")

        table = Table(
            show_header=True,
            header_style=f"bold {color}",
            border_style="dim",
            padding=(0, 1),
        )
        table.add_column("Model", style=f"bold {color}", width=40)
        table.add_column("Description", style="white")
        table.add_column("Input $/1K", justify="right", style="dim green")
        table.add_column("Output $/1K", justify="right", style="dim green")

        for mdl_name, desc in KNOWN_MODELS[prov]:
            price = PRICING.get(mdl_name, {})
            inp = f"${price.get('input', 0):.5f}" if price else "varies"
            out = f"${price.get('output', 0):.5f}" if price else "varies"
            table.add_row(mdl_name, desc, inp, out)

        console.print(Panel(
            table,
            title=f"[bold {color}]  {prov.upper()} Models  [/]",
            border_style=color,
        ))
        console.print()

    console.print("[dim]Usage: cortex chat --model groq/llama-3.3-70b-versatile[/dim]")


@main.command()
@click.argument('query')
@click.option('--config', '-c', default=None, help='Path to config file')
def search(query, config):
    """Search conversation memory."""
    from cortex.config import load_config
    from cortex.agent.memory import Memory

    cfg = load_config(config)
    if not cfg.memory.enabled:
        console.print("[yellow]Memory is disabled in config.[/]")
        return

    async def _search():
        mem = Memory(cfg.memory.db_path)
        await mem.init()
        results = await mem.search(query)
        await mem.close()
        return results

    results = asyncio.run(_search())

    if not results:
        console.print("[dim]No results found.[/]")
        return

    for r in results:
        panel = Panel(
            r["content"][:300],
            title=f"[bold]{r['role']}[/] (score: {r['score']})",
            border_style="cyan",
        )
        console.print(panel)


@main.command()
@click.option('--config', '-c', default=None, help='Path to config file')
def stats(config):
    """Show memory and usage statistics."""
    from cortex.config import load_config
    from cortex.agent.memory import Memory

    cfg = load_config(config)

    async def _stats():
        mem = Memory(cfg.memory.db_path)
        await mem.init()
        s = await mem.stats()
        await mem.close()
        return s

    if cfg.memory.enabled:
        s = asyncio.run(_stats())
        table = Table(title="Memory Statistics", header_style="bold cyan")
        table.add_column("Metric", style="white")
        table.add_column("Value", justify="right", style="bold green")
        table.add_row("Conversations", str(s["conversations"]))
        table.add_row("Messages", str(s["messages"]))
        table.add_row("Total Tokens", str(s["total_tokens"]))
        console.print(table)
    else:
        console.print("[yellow]Memory is disabled.[/]")


if __name__ == "__main__":
    main()
