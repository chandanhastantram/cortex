"""
Cortex System Tools
---
Built-in tools for the agent: package management and shell execution.
"""
from __future__ import annotations

import asyncio
import sys
import time
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from cortex.agent.tools import Tool


async def pip_install(package: str, upgrade: bool = False) -> str:
    """
    Install (or upgrade) a Python package via pip.

    Args:
        package: PyPI package name, e.g. 'requests' or 'requests==2.31.0'
        upgrade: If True, pass --upgrade flag to pip
    """
    cmd = [sys.executable, "-m", "pip", "install"]
    if upgrade:
        cmd.append("--upgrade")
    cmd.append(package)

    try:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
        if proc.returncode == 0:
            # Extract the 'Successfully installed ...' line if present
            out = stdout.decode(errors="replace")
            for line in out.splitlines():
                if "Successfully installed" in line or "already satisfied" in line.lower():
                    return f"[SUCCESS] {line.strip()}"
            return f"[SUCCESS] pip install {package} succeeded."
        else:
            err = stderr.decode(errors="replace").strip()
            return f"[ERROR] pip install {package} failed:\n{err[:800]}"
    except asyncio.TimeoutError:
        return f"[ERROR] pip install {package} timed out after 120 seconds."
    except Exception as e:
        return f"[ERROR] Exception while installing {package}: {e}"


async def shell_exec(command: str, timeout: int = 30, cwd: str | None = None) -> str:
    """
    Execute a shell command and return its output (stdout + stderr).

    Args:
        command: Shell command to run (runs via system shell)
        timeout: Maximum seconds to wait (default 30)
        cwd: Working directory (defaults to current directory)
    """
    start = time.monotonic()
    try:
        proc = await asyncio.create_subprocess_shell(
            command,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            cwd=cwd,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        elapsed = round((time.monotonic() - start) * 1000)
        out = stdout.decode(errors="replace").strip()
        status = "[SUCCESS]" if proc.returncode == 0 else "[ERROR]"
        header = f"{status} Exit code {proc.returncode} ({elapsed}ms)"
        if out:
            # Truncate very large outputs
            if len(out) > 2000:
                out = out[:2000] + "\n... [truncated]"
            return f"{header}\n{out}"
        return header
    except asyncio.TimeoutError:
        return f"[ERROR] Command timed out after {timeout} seconds: {command}"
    except Exception as e:
        return f"[ERROR] Exception running command: {e}"


async def pip_list() -> str:
    """List all installed Python packages."""
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, "-m", "pip", "list", "--format=columns",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, _ = await proc.communicate()
        out = stdout.decode(errors="replace").strip()
        lines = out.splitlines()
        # Return first 50 packages to avoid token explosion
        if len(lines) > 52:
            out = "\n".join(lines[:52]) + f"\n... and {len(lines) - 52} more packages"
        return f"[Packages]:\n{out}"
    except Exception as e:
        return f"[ERROR] Could not list packages: {e}"


def get_system_tools() -> list["Tool"]:
    """Return all system tools ready for registration with the agent."""
    from cortex.agent.tools import Tool

    return [
        Tool(
            name="pip_install",
            description=(
                "Install or upgrade a Python package using pip. Use this when you need a library "
                "that isn't currently installed, or when upgrading an existing one."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "package": {
                        "type": "string",
                        "description": "PyPI package name, e.g. 'requests' or 'pandas==2.1.0'",
                    },
                    "upgrade": {
                        "type": "boolean",
                        "description": "If true, upgrade the package if already installed",
                    },
                },
                "required": ["package"],
            },
            func=pip_install,
        ),
        Tool(
            name="shell_exec",
            description=(
                "Execute a shell command and return its output. Use for running scripts, "
                "checking files, listing directories, or any system-level operation."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "command": {
                        "type": "string",
                        "description": "The shell command to execute",
                    },
                    "timeout": {
                        "type": "integer",
                        "description": "Max seconds to wait (default 30, max 120)",
                    },
                    "cwd": {
                        "type": "string",
                        "description": "Working directory for the command (optional)",
                    },
                },
                "required": ["command"],
            },
            func=shell_exec,
        ),
        Tool(
            name="pip_list",
            description="List all currently installed Python packages.",
            parameters={
                "type": "object",
                "properties": {},
                "required": [],
            },
            func=pip_list,
        ),
    ]
