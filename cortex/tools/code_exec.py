"""
Cortex Code Execution Sandbox
---
Allows the agent to write, execute, and self-correct code autonomously.
Supports Python and Node.js execution with output/error capture.
"""
from __future__ import annotations

import asyncio
import sys
import tempfile
import textwrap
import time
from pathlib import Path


async def execute_python(code: str, timeout: int = 30) -> str:
    """
    Write Python code to a temp file and execute it.
    Returns stdout + stderr combined.

    Args:
        code: Valid Python source code to execute
        timeout: Max seconds to wait for completion (default 30)
    """
    # Write to temp file
    with tempfile.NamedTemporaryFile(
        mode="w", suffix=".py", delete=False, encoding="utf-8"
    ) as f:
        f.write(textwrap.dedent(code))
        tmp_path = Path(f.name)

    start = time.monotonic()
    try:
        proc = await asyncio.create_subprocess_exec(
            sys.executable, str(tmp_path),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        elapsed = round((time.monotonic() - start) * 1000)

        out = stdout.decode(errors="replace").strip()
        err = stderr.decode(errors="replace").strip()

        status = "[SUCCESS]" if proc.returncode == 0 else "[ERROR]"
        parts = [f"{status} Exit code {proc.returncode} ({elapsed}ms)"]
        if out:
            parts.append(f"--- stdout ---\n{out[:3000]}")
        if err:
            parts.append(f"--- stderr ---\n{err[:1000]}")
        return "\n".join(parts)

    except asyncio.TimeoutError:
        return f"[ERROR] Code execution timed out after {timeout}s"
    except Exception as e:
        return f"[ERROR] Execution failed: {e}"
    finally:
        try:
            tmp_path.unlink()
        except Exception:
            pass


async def execute_shell_script(script: str, timeout: int = 30) -> str:
    """
    Write a shell/batch script and execute it.
    Returns stdout + stderr combined.

    Args:
        script: Shell commands to run
        timeout: Max seconds to wait (default 30)
    """
    import platform
    is_windows = platform.system() == "Windows"
    suffix = ".bat" if is_windows else ".sh"

    with tempfile.NamedTemporaryFile(
        mode="w", suffix=suffix, delete=False, encoding="utf-8"
    ) as f:
        f.write(script)
        tmp_path = Path(f.name)

    start = time.monotonic()
    try:
        if is_windows:
            cmd = ["cmd", "/c", str(tmp_path)]
        else:
            tmp_path.chmod(0o755)
            cmd = [str(tmp_path)]

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
        )
        stdout, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        elapsed = round((time.monotonic() - start) * 1000)
        out = stdout.decode(errors="replace").strip()
        status = "[SUCCESS]" if proc.returncode == 0 else "[ERROR]"
        return f"{status} ({elapsed}ms)\n{out[:3000]}" if out else f"{status} ({elapsed}ms)"

    except asyncio.TimeoutError:
        return f"[ERROR] Script timed out after {timeout}s"
    except Exception as e:
        return f"[ERROR] Script failed: {e}"
    finally:
        try:
            tmp_path.unlink()
        except Exception:
            pass


async def write_file(path: str, content: str) -> str:
    """
    Write content to a file at the given path, creating parent directories as needed.

    Args:
        path: File path to write to (e.g. ~/project/main.py or C:/users/me/file.txt)
        content: Text content to write
    """
    try:
        p = Path(path).expanduser()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
        return f"[SUCCESS] Wrote {len(content)} bytes to {p}"
    except Exception as e:
        return f"[ERROR] Could not write file: {e}"


async def read_file(path: str, max_chars: int = 4000) -> str:
    """
    Read a file and return its contents.

    Args:
        path: File path to read
        max_chars: Maximum characters to return (default 4000)
    """
    try:
        p = Path(path).expanduser()
        if not p.exists():
            return f"[ERROR] File not found: {path}"
        content = p.read_text(encoding="utf-8", errors="replace")
        if len(content) > max_chars:
            content = content[:max_chars] + f"\n... [truncated {len(content)-max_chars} chars]"
        return f"[File: {p}]\n{content}"
    except Exception as e:
        return f"[ERROR] Could not read file: {e}"


def get_code_tools() -> list:
    """Return all code execution tools for registration."""
    from cortex.agent.tools import Tool

    return [
        Tool(
            name="execute_python",
            description=(
                "Write Python code to a temp file and execute it. Returns stdout and stderr. "
                "Use this to run computations, generate files, test logic, or automate tasks. "
                "The agent can observe the output and fix errors autonomously."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "code": {
                        "type": "string",
                        "description": "Valid Python source code to execute",
                    },
                    "timeout": {
                        "type": "integer",
                        "description": "Max seconds to wait (default 30)",
                    },
                },
                "required": ["code"],
            },
            func=execute_python,
        ),
        Tool(
            name="execute_shell_script",
            description=(
                "Write and execute a multi-line shell/batch script. "
                "Use for complex sequences of system commands."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "script": {
                        "type": "string",
                        "description": "Shell commands to run",
                    },
                    "timeout": {
                        "type": "integer",
                        "description": "Max seconds to wait (default 30)",
                    },
                },
                "required": ["script"],
            },
            func=execute_shell_script,
        ),
        Tool(
            name="write_file",
            description=(
                "Write content to a file at the given path. Creates parent directories. "
                "Use this to save code, text, reports, or any generated content to disk."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "File path to write (supports ~ for home directory)",
                    },
                    "content": {
                        "type": "string",
                        "description": "Text content to write to the file",
                    },
                },
                "required": ["path", "content"],
            },
            func=write_file,
        ),
        Tool(
            name="read_file",
            description=(
                "Read a file and return its contents. "
                "Use to inspect files the agent has created or that the user wants analyzed."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "path": {
                        "type": "string",
                        "description": "File path to read",
                    },
                    "max_chars": {
                        "type": "integer",
                        "description": "Max characters to return (default 4000)",
                    },
                },
                "required": ["path"],
            },
            func=read_file,
        ),
    ]
