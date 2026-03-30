"""
Cortex CLI
---
Command-line interface for the Cortex gateway.
"""
from __future__ import annotations

import asyncio
import sys

import click
from rich.console import Console
from rich.panel import Panel
from rich.table import Table
from rich import print as rprint

from cortex import __version__

console = Console()

BANNER = """
[bold white on blue]  CORTEX  [/]  [dim]v{}[/]
[dim]Your personal AI assistant. Simple. Powerful. Local-first. 🧠[/]
""".format(__version__)


@click.group(invoke_without_command=True)
@click.pass_context
@click.option('--version', '-v', is_flag=True, help='Show version')
def main(ctx, version):
    """Cortex — Personal AI Assistant Gateway 🧠"""
    if version:
        click.echo(f"cortex {__version__}")
        return
    if ctx.invoked_subcommand is None:
        console.print(BANNER)
        click.echo(ctx.get_help())


@main.command()
@click.option('--host', '-h', default=None, help='Host to bind to')
@click.option('--port', '-p', default=None, type=int, help='Port to bind to')
@click.option('--config', '-c', default=None, help='Path to config file')
def start(host, port, config):
    """Start the Cortex gateway server."""
    from cortex.config import load_config
    from cortex.gateway import Gateway

    console.print(BANNER)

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

    console.print(BANNER)
    console.print("[bold]Running diagnostics...[/]\n")

    checks = []

    # Config check
    try:
        cfg = load_config(config)
        checks.append(("Config file", "✅", f"Loaded from {config or DEFAULT_CONFIG_FILE}"))
    except Exception as e:
        checks.append(("Config file", "❌", str(e)))
        cfg = None

    # Python version
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}"
    ok = sys.version_info >= (3, 10)
    checks.append(("Python version", "✅" if ok else "❌", f"{py_ver} {'(ok)' if ok else '(need ≥3.10)'}"))

    # API key
    if cfg:
        has_key = bool(cfg.model.api_key)
        checks.append(("API key", "✅" if has_key else "⚠️",
                       "Set" if has_key else "Not set — set OPENAI_API_KEY or ANTHROPIC_API_KEY"))

    # Model
    if cfg:
        checks.append(("Model", "ℹ️", f"{cfg.model.provider}/{cfg.model.model}"))

    # Memory
    if cfg:
        checks.append(("Memory", "✅" if cfg.memory.enabled else "⚠️",
                       f"{'Enabled' if cfg.memory.enabled else 'Disabled'} — {cfg.memory.db_path}"))

    # Dependencies
    deps = {
        "fastapi": "fastapi",
        "uvicorn": "uvicorn",
        "openai": "openai",
        "anthropic": "anthropic",
        "aiosqlite": "aiosqlite",
    }
    for name, module in deps.items():
        try:
            __import__(module)
            checks.append((f"Package: {name}", "✅", "Installed"))
        except ImportError:
            checks.append((f"Package: {name}", "❌", "Not installed"))

    # Optional deps
    opt_deps = {
        "python-telegram-bot": "telegram",
        "discord.py": "discord",
    }
    for name, module in opt_deps.items():
        try:
            __import__(module)
            checks.append((f"Optional: {name}", "✅", "Available"))
        except ImportError:
            checks.append((f"Optional: {name}", "⬜", "Not installed (optional)"))

    # Render table
    table = Table(show_header=True, header_style="bold cyan")
    table.add_column("Check", style="white")
    table.add_column("Status", width=6, justify="center")
    table.add_column("Details", style="dim")

    for name, status, detail in checks:
        table.add_row(name, status, detail)

    console.print(table)

    errors = sum(1 for _, s, _ in checks if "❌" in s)
    warnings = sum(1 for _, s, _ in checks if "⚠️" in s)

    if errors:
        console.print(f"\n[red]Found {errors} error(s). Fix them before starting.[/]")
    elif warnings:
        console.print(f"\n[yellow]Found {warnings} warning(s). Cortex will work but may be limited.[/]")
    else:
        console.print("\n[green]All checks passed! Run `cortex start` to launch. 🚀[/]")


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
