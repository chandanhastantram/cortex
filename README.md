# 🧠 Cortex: True Agentic AI Gateway

[![Version](https://img.shields.io/badge/version-0.1.2-blue.svg)](https://github.com/chandanhastantram/cortex)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python 3.10+](https://img.shields.io/badge/python-3.10+-blue.svg)](https://www.python.org/downloads/)

**Cortex** is a high-performance, local-first AI agent gateway that transforms standard LLMs into fully autonomous agents. It doesn't just chat; it **plans, executes, and self-corrects** to achieve complex goals across your filesystem and the web.

---

## 📦 Installation

Cortex is available as a professional Python package. Install it globally with one command:

```bash
pip install chandan-cortex
```

To upgrade an existing installation to the latest version:
```bash
pip install --upgrade chandan-cortex
```

---

## ⚡ Quick Start

1. **Initialize your configuration**:
   ```bash
   cortex chat
   ```
   *The first run will prompt you to set up your API keys (Groq, OpenAI, or Anthropic) in `~/.cortex/cortex.yaml`.*

2. **Start chatting with the Agent**:
   ```bash
   cortex chat
   ```

---

## 🎮 Command Reference

Cortex uses "slash commands" to give you granular control over the agent during a session.

### 🤖 Core Commands
| Command | Detailed Description |
| :--- | :--- |
| `/run <goal>` | **Autonomous Mode**: The agent creates a plan using `plan_goal`, executes steps using available tools, and marks them complete. It will not stop until the goal is met or it hits a limit. |
| `/goals` | **Plan Monitor**: Displays a live table of all active and past autonomous goals, showing their step-by-step progress (e.g., `3/5 steps done`). |
| `/think` | **Inner Monologue**: Toggles the visibility of the `<think>` blocks. Seeing the thought process is highly recommended for complex debugging or research. |
| `/retry` | **Regenerate**: If the agent's last response was cut off or not what you wanted, `/retry` forces it to try again with the same context. |

### 🛠️ Direct Tool Access
Sometimes you want to use the agent's tools directly without waiting for a reasoning loop:
| Command | Action |
| :--- | :--- |
| `/shell <cmd>` | Executes a shell command instantly (e.g., `/shell dir` or `/shell git status`). |
| `/pip <args>` | Runs pip commands within the agent's environment (e.g., `/pip install numpy`). |
| `/file <path>` | Attaches a local file to the chat context so the agent can read and analyze it. |

### ⚙️ Session Management
| Command | Action |
| :--- | :--- |
| `/model <mdl>`| Change the model on the fly (e.g., `/model groq/llama-3.1-8b-instant`). |
| `/persona <p>` | Swap the agent's personality (e.g., `/persona code` or `/persona security`). |
| `/temp <val>`  | Adjust creativity (0.0 for logic/code, 1.0+ for creative writing). |
| `/dashboard`   | Opens the performance dashboard to monitor token speed and costs. |

---

## 🚀 How to Use Cortex Efficiently

### 1. Use `/run` for Multi-Step Tasks
Instead of asking "Can you write a script and then run it?", use:
`  ❯ /run find all .py files in this folder, check them for PEP8 errors, and save a report to report.md`
The agent will autonomously chain `shell_exec` → `execute_python` → `write_file`.

### 2. Monitor with `/think`
If an agent gets stuck in a loop, turn on `/think`. You will see exactly what the agent is diagnosing, allowing you to provide a tiny hint if it's looking in the wrong directory.

### 3. Leverage the Code Sandbox
The `execute_python` tool allows the agent to verify its logic. If you ask for a complex math calculation or data transformation, the agent will often write a small script to calculate the true answer rather than "hallucinating" the result.

### 4. Direct Piping with `/shell`
You can use `/shell` to quickly check your environment state without starting a full AI generation, saving time and tokens.

---

## 🛠️ Tool Suite Overview
- **System**: `shell_exec`, `pip_install`, `pip_list`
- **Web**: `web_fetch` (fetches any URL and converts it to clean Markdown)
- **Code Execution**: `execute_python`, `execute_shell_script`
- **File Management**: `write_file`, `read_file`
- **Reasoning**: `plan_goal`, `complete_step`, `add_task`

---

**Author**: Chandan  
**Repository**: [github.com/chandanhastantram/cortex](https://github.com/chandanhastantram/cortex)
