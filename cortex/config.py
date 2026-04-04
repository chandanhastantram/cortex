"""
Cortex Configuration System
---
YAML-based config with sensible defaults and env override support.
"""
from __future__ import annotations

import os
import yaml
from pathlib import Path
from typing import Any
from pydantic import BaseModel, Field


# ── Defaults ─────────────────────────────────────────────────────────
DEFAULT_CONFIG_DIR = Path.home() / ".cortex"
DEFAULT_CONFIG_FILE = DEFAULT_CONFIG_DIR / "cortex.yaml"
DEFAULT_DATA_DIR = DEFAULT_CONFIG_DIR / "data"
DEFAULT_PORT = 3100
DEFAULT_HOST = "127.0.0.1"


class ModelConfig(BaseModel):
    """AI model configuration."""
    provider: str = "openai"
    model: str = "gpt-4o"
    api_key: str = ""
    base_url: str | None = None
    temperature: float = 0.7
    max_tokens: int = 4096
    fallback_models: list[str] = Field(default_factory=lambda: [
        "anthropic/claude-sonnet-4-20250514",
        "openai/gpt-4o-mini",
    ])


class MemoryConfig(BaseModel):
    """Conversation memory / RAG configuration."""
    enabled: bool = True
    db_path: str = ""
    max_context_messages: int = 50
    summary_threshold: int = 100
    rag_enabled: bool = True
    rag_top_k: int = 5


class ChannelConfig(BaseModel):
    """Per-channel configuration."""
    enabled: bool = False
    token: str = ""
    allow_from: list[str] = Field(default_factory=list)
    dm_policy: str = "pairing"  # pairing | allowlist | open
    extra: dict[str, Any] = Field(default_factory=dict)


class GatewayConfig(BaseModel):
    """Gateway server configuration."""
    host: str = DEFAULT_HOST
    port: int = DEFAULT_PORT
    cors_origins: list[str] = Field(default_factory=lambda: ["*"])
    auth_token: str = ""


class TasksConfig(BaseModel):
    """Task manager configuration."""
    enabled: bool = True
    db_path: str = ""


class CortexConfig(BaseModel):
    """Root Cortex configuration."""
    name: str = "Cortex"
    persona: str = "You are Cortex, a helpful personal AI assistant. Be concise, friendly, and proactive."
    gateway: GatewayConfig = Field(default_factory=GatewayConfig)
    model: ModelConfig = Field(default_factory=ModelConfig)
    memory: MemoryConfig = Field(default_factory=MemoryConfig)
    tasks: TasksConfig = Field(default_factory=TasksConfig)
    channels: dict[str, ChannelConfig] = Field(default_factory=dict)
    workspace: str = ""

    def resolve_paths(self):
        """Resolve relative paths to absolute using config dir."""
        data_dir = DEFAULT_DATA_DIR
        data_dir.mkdir(parents=True, exist_ok=True)

        if not self.memory.db_path:
            self.memory.db_path = str(data_dir / "memory.db")
        if not self.tasks.db_path:
            self.tasks.db_path = str(data_dir / "tasks.db")
        if not self.workspace:
            self.workspace = str(DEFAULT_CONFIG_DIR / "workspace")

        Path(self.workspace).mkdir(parents=True, exist_ok=True)


def load_config(path: str | Path | None = None) -> CortexConfig:
    """Load config from YAML file, falling back to defaults."""
    config_path = Path(path) if path else DEFAULT_CONFIG_FILE

    data: dict[str, Any] = {}
    if config_path.exists():
        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}

    # ── Env overrides ────────────────────────────────────────────
    env_map = {
        "OPENAI_API_KEY": ("model", "api_key"),
        "ANTHROPIC_API_KEY": ("model", "api_key"),
        "GROQ_API_KEY": ("model", "api_key"),
        "CORTEX_MODEL": ("model", "model"),
        "CORTEX_PORT": ("gateway", "port"),
        "CORTEX_HOST": ("gateway", "host"),
        "CORTEX_AUTH_TOKEN": ("gateway", "auth_token"),
        "TELEGRAM_BOT_TOKEN": ("channels", "telegram", "token"),
        "DISCORD_BOT_TOKEN": ("channels", "discord", "token"),
        "SLACK_BOT_TOKEN": ("channels", "slack", "token"),
    }

    for env_key, config_path_parts in env_map.items():
        val = os.environ.get(env_key)
        if val:
            obj = data
            for part in config_path_parts[:-1]:
                obj = obj.setdefault(part, {})
            obj[config_path_parts[-1]] = val

    # Auto-detect provider from API keys
    if not data.get("model", {}).get("provider"):
        if os.environ.get("ANTHROPIC_API_KEY"):
            data.setdefault("model", {})["provider"] = "anthropic"
            data["model"].setdefault("model", "claude-sonnet-4-20250514")
        elif os.environ.get("GROQ_API_KEY"):
            data.setdefault("model", {})["provider"] = "groq"
            data["model"].setdefault("model", "llama-3.3-70b-versatile")
            # Only set api_key from GROQ_API_KEY if not already set by another env var
            if not data["model"].get("api_key"):
                data["model"]["api_key"] = os.environ.get("GROQ_API_KEY", "")

    config = CortexConfig(**data)
    config.resolve_paths()
    return config


def save_config(config: CortexConfig, path: str | Path | None = None):
    """Save config to YAML."""
    config_path = Path(path) if path else DEFAULT_CONFIG_FILE
    config_path.parent.mkdir(parents=True, exist_ok=True)

    data = config.model_dump(exclude_defaults=False)
    with open(config_path, "w", encoding="utf-8") as f:
        yaml.dump(data, f, default_flow_style=False, sort_keys=False)


def generate_example_config() -> str:
    """Generate an example config YAML string."""
    return """\
# Cortex Configuration
# Docs: https://github.com/chandanhastantram/cortex

name: Cortex
persona: >
  You are Cortex, a helpful personal AI assistant.
  Be concise, friendly, and proactive.

gateway:
  host: 127.0.0.1
  port: 3100
  auth_token: ""  # Set for remote access

model:
  provider: openai       # openai | anthropic | groq | ollama
  model: gpt-4o          # Model name
  api_key: ""            # Or set OPENAI_API_KEY / ANTHROPIC_API_KEY / GROQ_API_KEY env var
  temperature: 0.7
  max_tokens: 4096
  fallback_models:
    - anthropic/claude-sonnet-4-20250514
    - openai/gpt-4o-mini

# Groq (ultra-fast inference — 500+ tokens/sec)
# provider: groq
# model: llama-3.3-70b-versatile
# Or set GROQ_API_KEY env var for auto-detection

memory:
  enabled: true
  rag_enabled: true
  rag_top_k: 5
  max_context_messages: 50

tasks:
  enabled: true

channels:
  telegram:
    enabled: false
    token: ""             # Or set TELEGRAM_BOT_TOKEN env var
    dm_policy: pairing
  discord:
    enabled: false
    token: ""             # Or set DISCORD_BOT_TOKEN env var
    dm_policy: pairing
  slack:
    enabled: false
    token: ""             # Or set SLACK_BOT_TOKEN env var
    dm_policy: allowlist
"""
