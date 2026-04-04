"""
Cortex CLI
---
Command-line interface for the Cortex gateway.
"""
from __future__ import annotations

import asyncio
import sys
import time
import threading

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
from rich import print as rprint

from cortex import __version__

console = Console()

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


def _print_banner():
    """Print the Cortex banner with gradient colors."""
    colors = ["bright_cyan", "cyan", "bright_blue", "blue", "bright_magenta"]
    lines = BANNER_ART.strip("\n").split("\n")
    for i, line in enumerate(lines):
        color = colors[i % len(colors)]
        console.print(f"[bold {color}]{line}[/]")
    console.print(f"\n  [dim]v{__version__}[/]  [bold cyan]Personal AI Assistant Gateway[/]\n")


# ── Slash commands for chat REPL ──────────────────────────────────────────────
CHAT_COMMANDS = {
    "/exit":    "Exit the chat session",
    "/quit":    "Exit the chat session",
    "/new":     "Start a new conversation",
    "/clear":   "Clear the screen",
    "/history": "Show recent conversation history",
    "/model":   "Show current model info",
    "/tools":   "List available agent tools",
    "/stats":   "Show token usage statistics",
    "/help":    "Show this help message",
}


def _show_chat_help():
    table = Table(show_header=True, header_style="bold cyan", box=None, padding=(0, 2))
    table.add_column("Command", style="bold yellow", width=12)
    table.add_column("Description", style="dim white")
    for cmd, desc in CHAT_COMMANDS.items():
        table.add_row(cmd, desc)
    console.print(Panel(table, title="[bold cyan]Chat Commands[/]", border_style="cyan"))


def _status_bar(conv_id: str, model: str, tokens_in: int, tokens_out: int) -> str:
    """Build a compact status bar string."""
    cid = conv_id[:8] if conv_id else "new"
    return (
        f"[dim]conv:[cyan]{cid}[/cyan]  "
        f"model:[cyan]{model}[/cyan]  "
        f"in:[green]{tokens_in}[/green]  "
        f"out:[green]{tokens_out}[/green][/dim]"
    )


async def _run_chat_session(agent, config):
    """The interactive terminal chat session."""
    try:
        from prompt_toolkit import PromptSession
        from prompt_toolkit.history import InMemoryHistory
        from prompt_toolkit.styles import Style
        from prompt_toolkit.formatted_text import HTML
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

    if pt_available:
        style = Style.from_dict({
            "prompt": "bold #00d7ff",
        })
        session: PromptSession = PromptSession(
            history=InMemoryHistory(),
            style=style,
        )

    while True:
        # Prompt
        try:
            if pt_available:
                try:
                    status = _status_bar(conversation_id or "", model_label, total_in, total_out)
                    console.print(status)
                    user_input = await asyncio.get_event_loop().run_in_executor(
                        None,
                        lambda: session.prompt("  ❯ ")
                    )
                except (EOFError, KeyboardInterrupt):
                    break
            else:
                console.print(_status_bar(conversation_id or "", model_label, total_in, total_out))
                try:
                    user_input = input("  ❯ ")
                except (EOFError, KeyboardInterrupt):
                    break
        except Exception:
            break

        user_input = user_input.strip()
        if not user_input:
            continue

        # ── Slash command handlers ──────────────────────────────────────────
        if user_input in ("/exit", "/quit"):
            console.print("\n[bold cyan]Goodbye![/]\n")
            break

        elif user_input == "/new":
            conversation_id = None
            total_in = 0
            total_out = 0
            console.print("[green]✓[/] Started a new conversation.\n")
            continue

        elif user_input == "/clear":
            console.clear()
            _print_banner()
            continue

        elif user_input == "/help":
            _show_chat_help()
            continue

        elif user_input == "/model":
            table = Table(show_header=False, box=None, padding=(0, 2))
            table.add_column("Key", style="bold cyan")
            table.add_column("Value", style="white")
            table.add_row("Provider", config.model.provider)
            table.add_row("Model", config.model.model)
            table.add_row("Temperature", str(config.model.temperature))
            table.add_row("Max Tokens", str(config.model.max_tokens))
            console.print(Panel(table, title="[bold cyan]Model Info[/]", border_style="cyan"))
            continue

        elif user_input == "/tools":
            if agent.tools:
                table = Table(show_header=True, header_style="bold cyan", box=None, padding=(0, 2))
                table.add_column("Tool", style="bold yellow")
                table.add_column("Description", style="dim white")
                for name, tool in agent.tools.items():
                    table.add_row(name, tool.description[:80])
                console.print(Panel(table, title="[bold cyan]Available Tools[/]", border_style="cyan"))
            else:
                console.print("[dim]No tools registered.[/]")
            continue

        elif user_input == "/stats":
            table = Table(show_header=False, box=None, padding=(0, 2))
            table.add_column("Key", style="bold cyan")
            table.add_column("Value", style="bold green")
            table.add_row("Session Input Tokens", str(total_in))
            table.add_row("Session Output Tokens", str(total_out))
            table.add_row("Session Total Tokens", str(total_in + total_out))
            table.add_row("Conversation ID", conversation_id or "none")
            usage = agent.model.usage.summary()
            table.add_row("Total Requests", str(usage["total_requests"]))
            table.add_row("Total Cost (USD)", f"${usage['total_cost_usd']:.6f}")
            console.print(Panel(table, title="[bold cyan]Session Stats[/]", border_style="cyan"))
            continue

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

        # ── AI Response with streaming ──────────────────────────────────────
        console.print()

        # Animated thinking spinner
        full_response = ""
        start_time = time.monotonic()

        response_text = Text()
        spinner_done = False

        # Stream response with live display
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
                # Collect streaming response
                first_token = True
                async for chunk in agent.chat_stream(user_input, conversation_id):
                    if chunk["type"] == "token":
                        tok = chunk["content"]
                        full_response += tok
                        if first_token:
                            live.stop()
                            first_token = False
                        conversation_id = chunk.get("conversation_id") or conversation_id
                    elif chunk["type"] == "tool_use":
                        tool_name = chunk.get("name", "unknown")
                        console.print(f"\n[bold magenta]Using tool:[/] [yellow]{tool_name}[/]")
                    elif chunk["type"] == "done":
                        conversation_id = chunk.get("conversation_id") or conversation_id
                        latency = chunk.get("latency_ms", 0)

            # Render the final response
            elapsed = round((time.monotonic() - start_time) * 1000)
            console.print(Panel(
                Markdown(full_response) if full_response else "[dim](no response)[/]",
                title="[bold cyan]Cortex[/bold cyan]",
                border_style="bright_blue",
                padding=(1, 2),
            ))

            # Compact footer with timing
            token_count = len(full_response.split())  # rough estimate
            console.print(
                f"  [dim]{elapsed}ms  ~{token_count} words[/dim]\n"
            )

            # Update totals (actual token counts updated on done)
            total_out += token_count

        except KeyboardInterrupt:
            console.print("\n[yellow]Interrupted.[/]\n")
            continue
        except Exception as e:
            console.print(f"\n[red]Error: {e}[/]\n")
            continue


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

    _print_banner()

    cfg = load_config(config)

    # Apply model override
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
        f"[bold]Memory:[/] [{'green' if cfg.memory.enabled else 'yellow'}]{'on' if cfg.memory.enabled else 'off'}[/]",
        title="[bold cyan]Starting Cortex Chat[/]",
        border_style="cyan",
        padding=(0, 2),
    ))
    console.print("[dim]  Tip: Use /help to see available commands[/dim]\n")

    # Animated sparkle loading
    with console.status("[bold cyan]Initializing agent...[/]", spinner="dots2"):
        async def _boot():
            agent = AgentRuntime(cfg)
            await agent.start()
            for tool in get_system_tools():
                agent.register_tool(tool)
            return agent

        agent = asyncio.run(_boot())

    console.print("[bold green]✓[/] Agent ready!\n")

    # Run the interactive session
    try:
        asyncio.run(_run_chat_session(agent, cfg))
    finally:
        asyncio.run(agent.stop())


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

    # Config check
    try:
        cfg = load_config(config)
        checks.append(("Config file", "[OK]", f"Loaded from {config or DEFAULT_CONFIG_FILE}"))
    except Exception as e:
        checks.append(("Config file", "[FAIL]", str(e)))
        cfg = None

    # Python version
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    ok = sys.version_info >= (3, 10)
    checks.append(("Python version", "[OK]" if ok else "[FAIL]", f"{py_ver} {'(ok)' if ok else '(need ≥3.10)'}"))

    # API keys
    if cfg:
        has_key = bool(cfg.model.api_key)
        checks.append(("API key", "[OK]" if has_key else "[WARN]",
                       "Set" if has_key else "Not set — set OPENAI_API_KEY / ANTHROPIC_API_KEY / GROQ_API_KEY"))
        # Groq specific
        groq_key = os.environ.get("GROQ_API_KEY", "")
        checks.append(("GROQ_API_KEY", "[OK]" if groq_key else "[ ]",
                       "Set" if groq_key else "Not set (optional — needed for groq provider)"))

    # Model
    if cfg:
        checks.append(("Model", "[INFO]", f"{cfg.model.provider}/{cfg.model.model}"))

    # Memory
    if cfg:
        checks.append(("Memory", "[OK]" if cfg.memory.enabled else "[WARN]",
                       f"{'Enabled' if cfg.memory.enabled else 'Disabled'} — {cfg.memory.db_path}"))

    # Core dependencies
    deps = {
        "fastapi":    "fastapi",
        "uvicorn":   "uvicorn",
        "openai":    "openai",
        "anthropic": "anthropic",
        "aiosqlite": "aiosqlite",
        "rich":      "rich",
        "click":     "click",
    }
    for name, module in deps.items():
        try:
            __import__(module)
            checks.append((f"Package: {name}", "[OK]", "Installed"))
        except ImportError:
            checks.append((f"Package: {name}", "[FAIL]", "Not installed"))

    # Optional deps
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

    # Render table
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
