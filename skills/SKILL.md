---
name: tokenguard
description: >
  TokenGuard v2 — Universal API budget enforcement and token optimization middleware.
  Enforces hard limits on requests/min, requests/day, and tokens/day. Provides
  multi-layer caching, context compression, budget-aware model selection, and
  provider fallback. Works as MCP server, OpenAI-compatible HTTP proxy, or Python import.
  Use for ALL LLM API calls to prevent overruns and reduce token usage by 30-50%.
---

# TokenGuard v2 — API Budget Enforcement & Token Optimization

## What It Does

TokenGuard is a middleware layer between agents and LLM APIs that:

1. **Enforces hard budgets** — Never exceeds API limits (5 req/min, 500 req/day, 1M tokens/day)
2. **Reduces token usage** — 30-50% reduction via caching, compression, batching
3. **Adapts to budget pressure** — Auto-downgrades models, reduces max_tokens as budget depletes
4. **Works everywhere** — MCP server, HTTP proxy, Python import, or SKILL.md

## Quick Start

### Check if TokenGuard is running
```bash
curl -s http://localhost:9100/health
curl -s http://localhost:9100/budget/status | python3 -m json.tool
```

### Start the proxy
```bash
# Start HTTP proxy on port 9100
python3 -m tokenguard.cli start

# Or in background
nohup python3 -m tokenguard.cli start > /tmp/tokenguard.log 2>&1 &
```

### Start MCP server (for Claude Code, Cursor, etc.)
```bash
python3 -m tokenguard.cli mcp
```

## Integration Modes

### Mode 1: OpenAI-Compatible HTTP Proxy (Codex, OpenCode, any OpenAI SDK)

Point any agent's `base_url` at TokenGuard:

```python
from openai import AsyncOpenAI
client = AsyncOpenAI(
    base_url="http://localhost:9100/v1",
    api_key="not-needed"  # TokenGuard handles provider auth
)
```

Or set environment variable:
```bash
export OPENAI_BASE_URL="http://localhost:9100/v1"
export OPENAI_API_KEY="not-needed"
```

### Mode 2: MCP Server (Claude Code, Cursor, MCP-compatible agents)

Add to MCP client config:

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

Available MCP tools:
- `llm_chat(prompt, model?, max_tokens?)` — Chat with budget enforcement
- `llm_batch(task, items[])` — Batch processing (N items in 1 call)
- `budget_status()` — Current budget status
- `budget_update(daily_tokens?, daily_requests?, rpm?)` — Update limits
- `cache_stats()` — Cache statistics
- `cache_clear()` — Clear caches
- `usage_report(days=7)` — Historical usage

### Mode 3: Python Import (scripts, cron jobs, custom workflows)

```python
import sys
sys.path.insert(0, '/home/ubuntu/tokenguard')
from tokenguard.server.pipeline import RequestPipeline

pipeline = RequestPipeline()
result = pipeline.process_request(
    messages=[{"role": "user", "content": "Hello"}],
    model="qwen3-coder:480b",
)
print(result["choices"][0]["message"]["content"])
print(f"Budget: {result['budget_status']}")
```

### Mode 4: CLI (testing, monitoring, cron)

```bash
# Check status
python3 -m tokenguard.cli status

# Quick chat test
python3 -m tokenguard.cli chat "Summarize this: ..." --model qwen3-coder:480b

# Cache stats
python3 -m tokenguard.cli cache stats

# Usage report
python3 -m tokenguard.cli report --days 7
```

## Budget Policy

| Budget Level | Tokens Remaining | Behavior |
|---|---|---|
| NORMAL | >70% | Full max_tokens (4096), any model |
| REDUCED | 40-70% | Reduced max_tokens (2048), prefer efficient models |
| CONSTRAINED | 20-40% | Low max_tokens (1024), force cheap models |
| EMERGENCY | <20% | Minimal max_tokens (512), smallest model, critical only |

## Agent Behavior Rules

When using TokenGuard, agents should:

1. **Check budget before large operations**:
   ```bash
   python3 -m tokenguard.cli status
   ```

2. **Use batch processing for 3+ similar items**:
   ```python
   # Instead of N individual calls:
   result = pipeline.process_request(
       messages=[{"role": "user", "content": "Sentiment for each:\n1. Great\n2. Bad\n3. OK\n\nReturn JSON array."}],
       response_format="json",
   )
   ```

3. **Adapt to budget level**:
   - NORMAL: Proceed as usual
   - REDUCED: Reduce verbosity, avoid deep reasoning chains
   - CONSTRAINED: Minimal responses, no chain-of-thought
   - EMERGENCY: Only essential requests, use cached results

4. **Never bypass TokenGuard** — All API calls should go through the proxy

## Configuration

Config file: `~/.tokenguard/config.yaml`

```yaml
proxy:
  host: 127.0.0.1
  port: 9100

budget:
  rpm: 5
  daily_requests: 500
  daily_tokens: 1000000
  safety_margin_pct: 0.90
  min_interval_seconds: 13.0

cache:
  l1_max_size: 1000
  l1_ttl_seconds: 3600
  l2_enabled: true
  l2_ttl_seconds: 86400

compression:
  enabled: true
  max_messages: 10
  strip_sections: true
  dedup: true

provider_priority:
  - openrouter
  - ollama_cloud
  - groq
  - google
  - ollama
```

## API Endpoints (HTTP Proxy)

| Endpoint | Method | Description |
|---|---|---|
| `/health` | GET | Health check |
| `/v1/chat/completions` | POST | OpenAI-compatible chat |
| `/v1/models` | GET | List models |
| `/budget/status` | GET | Budget status |
| `/budget/update` | POST | Update limits |
| `/cache/stats` | GET | Cache statistics |
| `/cache/clear` | POST | Clear cache |

## Files

| File | Purpose |
|---|---|
| `~/tokenguard/tokenguard/` | Main package |
| `~/.tokenguard/config.yaml` | Configuration |
| `~/.tokenguard/usage.db` | SQLite state (usage, cache) |
| `~/.tokenguard/.env` | API keys (if not in environment) |

## Troubleshooting

```bash
# Check if proxy is running
curl -s http://localhost:9100/health

# Check budget status
python3 -m tokenguard.cli status

# View recent logs
tail -f /tmp/tokenguard.log

# Reset budget (new day or manual)
python3 -c "
from tokenguard.core.state import StateStore
s = StateStore()
s.set_usage(requests=0, tokens=0)
print('Budget reset')
"
```
