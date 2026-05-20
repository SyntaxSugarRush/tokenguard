# TokenGuard v2 — API Budget Enforcement & Token Optimization

**Universal middleware layer for AI agents that enforces API budgets and reduces token usage by 30-50%.**

## Features

- **Budget Enforcement** — Hard limits on req/min, req/day, tokens/day. Never overspends.
- **Adaptive Behavior** — Auto-downgrades models and reduces output as budget depletes
- **Two-Layer Caching** — L1 in-memory LRU + L2 SQLite disk cache. 40-70% call reduction.
- **Context Compression** — Truncates history, deduplicates, strips verbose sections
- **Provider Fallback** — Tries multiple providers on failure
- **Persistent State** — SQLite-backed. Survives crashes, restarts, OOM kills.
- **Universal Integration** — Works with any agent via HTTP proxy, MCP, Python import, or SKILL.md

## Quick Start

```bash
# Install
cd ~/tokenguard && bash install.sh

# Start proxy
tokenguard start

# Check status
tokenguard status
```

## Integration

### OpenAI SDK (Codex, OpenCode, any agent)
```python
from openai import AsyncOpenAI
client = AsyncOpenAI(base_url="http://localhost:9100/v1", api_key="not-needed")
```

### MCP Server (Claude Code, Cursor)
```json
{
  "mcpServers": {
    "tokenguard": {
      "command": "python3",
      "args": ["-m", "tokenguard.cli", "mcp"]
    }
  }
}
```

### Python Import
```python
from tokenguard.server.pipeline import RequestPipeline
pipeline = RequestPipeline()
result = pipeline.process_request(messages=[{"role": "user", "content": "Hello"}])
```

### Hermes / OpenClaw
Install the skill: `cp skills/SKILL.md ~/.hermes/skills/tokenguard/SKILL.md`

## Architecture

```
Agent → TokenGuard Proxy → Provider Adapters → OpenRouter / Ollama / Groq / Google
         ↓
    Budget Engine (SQLite)
    Cache L1 (memory) + L2 (disk)
    Context Compressor
    Model Selector (budget-aware)
    Rate Limiter (sliding window)
```

## Budget Policy

| Level | Tokens Used | Behavior |
|---|---|---|
| NORMAL | <30% | Full max_tokens (4096), any model |
| REDUCED | 30-60% | Reduced max_tokens (2048) |
| CONSTRAINED | 60-80% | Low max_tokens (1024), cheap models |
| EMERGENCY | >80% | Minimal (512), smallest model |

## API Endpoints

| Endpoint | Description |
|---|---|
| `GET /health` | Health check |
| `POST /v1/chat/completions` | OpenAI-compatible chat |
| `GET /v1/models` | List models |
| `GET /budget/status` | Budget status |
| `POST /budget/update` | Update limits |
| `GET /cache/stats` | Cache statistics |
| `POST /cache/clear` | Clear cache |

## MCP Tools

| Tool | Description |
|---|---|
| `llm_chat(prompt, model?, max_tokens?)` | Chat with budget enforcement |
| `llm_batch(task, items[])` | Batch processing |
| `budget_status()` | Current budget |
| `budget_update(limits)` | Update limits |
| `cache_stats()` | Cache statistics |
| `cache_clear()` | Clear caches |
| `usage_report(days=7)` | Historical usage |

## Files

```
~/tokenguard/                  # Main package
~/.tokenguard/config.yaml      # Configuration
~/.tokenguard/usage.db         # SQLite state
~/.tokenguard/.env             # API keys
```

## License

MIT
