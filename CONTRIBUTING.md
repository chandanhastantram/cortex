# Contributing to Cortex

Thanks for considering contributing to Cortex! 🧠

## Getting Started

1. Fork the repo
2. Clone your fork:
   ```bash
   git clone https://github.com/<your-username>/cortex.git
   cd cortex
   ```
3. Install in development mode:
   ```bash
   pip install -e ".[dev]"
   ```
4. Run the doctor:
   ```bash
   cortex doctor
   ```

## Development

```bash
# Run the gateway
cortex start

# Run tests
pytest

# Lint
ruff check cortex/
```

## Project Structure

```
cortex/
├── agent/          # AI runtime, models, memory
├── channels/       # Messaging channel plugins
├── tools/          # Task manager, cron, etc.
├── web/            # FastAPI server + dashboard
│   └── static/     # HTML/CSS/JS dashboard
├── utils/          # Logger, security helpers
├── cli.py          # CLI commands
├── config.py       # YAML configuration
└── gateway.py      # Main gateway orchestrator
```

## Adding a New Channel

1. Create `cortex/channels/yourname.py`
2. Subclass `ChannelPlugin` from `cortex.channels.base`
3. Implement `start()`, `stop()`, and `send()`
4. Register it in `cortex/gateway.py`

## Code Style

- Use `ruff` for linting
- Type hints everywhere
- Docstrings on public APIs
- Keep it simple — Cortex values simplicity over complexity

## Pull Requests

- AI/vibe-coded PRs welcome! 🤖
- Keep PRs focused on one change
- Add tests for new features
- Update the README if needed

## License

MIT — see [LICENSE](LICENSE)
