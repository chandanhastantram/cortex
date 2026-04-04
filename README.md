# Cortex

**Your personal AI assistant gateway. Simple. Powerful. Local-first.**

[![PyPI version](https://img.shields.io/pypi/v/chandan-cortex.svg)](https://pypi.org/project/chandan-cortex/)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

Cortex is an enterprise-grade agentic AI system designed for personal use. It connects to multiple model providers (OpenAI, Anthropic, Groq, Ollama), acts as a unified gateway, and provides an immersive interactive CLI, background task tracking, and powerful autonomous tool execution.

---

## Features

- **Ultra-Fast Inference via Groq**: Native support for Groq's LLaMA 3.3 and DeepSeek R1 models out of the box.
- **Immersive CLI `cortex chat`**: A beautiful, terminal-based REPL experience (similar to Claude Code or Ollama) with real-time streaming, animations, and slash commands.
- **Built-in Agent Tools**: Powerful autonomous tools injected securely into the runtime:
  - `pip_install` / `pip_list`: Give the AI the ability to install new Python capabilities dynamically.
  - `shell_exec`: Allow the AI to inspect your file system or run commands.
  - `add_task`: Track your personal built-in `tasks.db` list.
- **Persistent Memory**: SQLite-backed conversation history and SQLite-based RAG integration.
- **Multi-Channel Gateway**: Hook up Cortex to respond directly in Telegram, Discord, or Slack out of the box.

---

## Installation

Cortex is now available on PyPI!

```bash
# Install universally via pip
pip install chandan-cortex

# Optional: Install with Groq support and beautiful terminal UI dependencies
pip install chandan-cortex[groq]
```

---

## Quick Start

### 1. Configure the Gateway

Run the interactive `cortex init` to generate a base configuration file:

```bash
cortex init
```

By default this writes to `~/.cortex/cortex.yaml`.

You can set your API keys as environment variables. Cortex will automatically detect them. Using **Groq** is highly recommended for an ultra-fast local feel:

```bash
# For Windows PowerShell
$env:GROQ_API_KEY="your_groq_api_key"

# For Mac/Linux
export GROQ_API_KEY="your_groq_api_key"
```

### 2. Enter the Chat REPL

Experience the beautiful terminal REPL:

```bash
cortex chat
```

It supports 18 advanced slash commands, turning your terminal into a powerful workstation. A few highlights:
- `/model <provider/name>`: Hot-swap your model mid-conversation (e.g. `/model groq/llama-3.1-8b-instant`)
- `/persona <name>`: Switch system prompt rules on the fly (e.g. `/persona code` or `/persona debug`)
- `/file <path>`: Attach scripts, logs, or text files directly to the chat context for analysis
- `/dashboard`: Open a live-updating TUI dashboard showing token usage, memory stats, and system latency
- `/tasks`: Interactive terminal UI to manage your `tasks.db` todo list
- `/pip install <pkg>` & `/shell <cmd>`: Direct tool execution bypassing the AI agent loop

**Test out the agent's autonomous tools! Try asking:**

> _"What is the current time? Please run a python script to check it."_  
> _"Fetch example.com and summarize it."_
> _"What python packages do I have installed?"_

### 3. List Available Models

See all models from OpenAI, Anthropic, Groq, and Ollama that Cortex natively routes to:

```bash
cortex models
cortex models --provider groq
```

### 4. Run the Health Doctor

Checking if your configuration and keys are correctly registered:

```bash
cortex doctor
```

### 5. Launch the Web / Gateway Server

To run the REST API and host the internal Web Dashboard:

```bash
cortex start --port 3100
```

Then visit: `http://localhost:3100`

---

## Configuration Details

Cortex looks for `cortex.yaml` in `~/.cortex/cortex.yaml`. Here is a minimal example setting Groq as the default:

```yaml
name: Cortex
persona: >
  You are Cortex, a highly capable software engineer and personal AI.
  You are concise, direct, and leverage your provided tools effectively.

gateway:
  host: 127.0.0.1
  port: 3100

model:
  provider: groq
  model: llama-3.3-70b-versatile
  temperature: 0.7
  max_tokens: 4096

memory:
  enabled: true
  rag_enabled: true

tasks:
  enabled: true
```



## Contributing

Contributions are heavily encouraged.

```bash
# Clone the repository
git clone https://github.com/chandanhastantram/cortex.git
cd cortex

# Setup local Dev Environment
python -m venv venv
venv\Scripts\Activate
pip install -e .[all,dev]
```

## License

MIT License - see `LICENSE` for details.
