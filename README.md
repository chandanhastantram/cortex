# 🧠 Cortex: True Agentic AI Gateway

[![Version](https://img.shields.io/badge/version-0.1.2-blue.svg)](https://github.com/chandanhastantram/cortex)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

**Cortex** is a high-performance, local-first AI agent gateway that transforms standard LLMs (via Groq, OpenAI, or Anthropic) into fully autonomous agents. Unlike standard chatbots, Cortex can plan complex goals, execute code, manage your system, and self-correct when things go wrong.

---

## 🚀 Key Features (v0.1.2: The Agentic Update)

- **🤖 True Agentic Runtime**: Uses a 10-turn ReAct loop with explicit reasoning traces (`<think>` blocks).
- **📋 Autonomous Planning**: Automatically breaks complex goals into sub-tasks via a persistent Goal Planner.
- **💻 Code Sandbox**: Writes, executes, and debugs Python and Shell code in a secure local environment.
- **⚡ Ultra-fast Inference**: Native support for Groq (500+ tokens/sec) for near-instant agent responses.
- **🧠 Persistent Memory**: SQLite-backed conversation history with TF-IDF RAG for long-term recall.
- **🛠️ 12-Tool Suite**: Built-in tools for `pip`, `shell`, `web_search`, `file_io`, and `task_management`.

---

## 📦 Installation

Install directly from PyPI:
```bash
pip install chandan-cortex
```

Or for the latest development version:
```bash
git clone https://github.com/chandanhastantram/cortex.git
cd cortex
pip install -e .
```

---

## 🎮 CLI Usage

Start the interactive agentic REPL:
```bash
cortex chat
```

### ⚡ New Agentic Commands
| Command | Action |
| :--- | :--- |
| `/run <goal>` | Starts an **autonomous session** to achieve a complex goal without user input. |
| `/goals` | Lists all active, pending, and completed autonomous goals. |
| `/think` | Toggle the visibility of the agent's **reasoning trace** (inner monologue). |
| `/model` | Hot-swap models mid-session (e.g., `/model groq/llama-3.3-70b-versatile`). |
| `/dashboard` | Opens a live TUI showing token usage, costs, and memory stats. |

---

## 🛠️ The Tool Suite
Cortex comes out of the box with a powerful set of tools that the agent uses autonomously:

- **System**: `shell_exec`, `pip_install`, `pip_list`
- **Search**: `web_fetch`, `search_results`
- **Code**: `execute_python`, `execute_shell_script`
- **File**: `write_file`, `read_file`
- **Internal**: `plan_goal`, `complete_step`, `add_task`

---

## ⚙️ Configuration

Cortex initializes a configuration file at `~/.cortex/cortex.yaml` on first run.

```yaml
model:
  provider: groq
  model: llama-3.3-70b-versatile
  api_key: "YOUR_API_KEY"
  temperature: 0.7
  max_tokens: 8192

memory:
  enabled: true
  rag_enabled: true
```

---

## 🛡️ Self-Correction & Reasoning
Cortex doesn't just fail quietly. If a tool returns an error, the agent:
1. **Detects** the failure in its reasoning trace.
2. **Diagnoses** the cause (e.g., "FileNotFound" or "SyntaxError").
3. **Corrects** the command or code autonomously.
4. **Retries** the execution (up to 2 times per step).

---

## 🤝 Contributing
Contributions are welcome! Please feel free to submit a Pull Request.

**Author**: Chandan  
**Repository**: [github.com/chandanhastantram/cortex](https://github.com/chandanhastantram/cortex)
