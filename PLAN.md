# API Budget Enforcement System Plan

## Objective

Build a middleware layer that guarantees all outbound API requests comply with these limits:

- **5 requests per minute**
- **500 requests per day**
- **1,000,000 tokens per day**

The system must:

- Prevent hard-limit violations before requests are sent
- Queue and throttle requests automatically
- Track token usage accurately
- Support concurrent agent workflows
- Recover safely after crashes/restarts
- Provide observability and metrics

---

# High-Level Architecture

```text
Agent
  ↓
Request Manager
  ↓
Rate Limit Controller
  ↓
Token Budget Controller
  ↓
Persistent Usage Store
  ↓
API Provider
```

---

# Core Components

## 1. Central Request Manager

### Responsibility

Acts as the single gateway for ALL API calls.

No agent/tool may call the API directly.

### Required Features

- Async queue
- Request scheduling
- Priority support
- Retry handling
- Token estimation
- Budget validation
- Logging

### Suggested Tech

Python:
- `asyncio`
- `aiohttp`
- `httpx`

NodeJS:
- `BullMQ`
- `Bottleneck`
- `p-queue`

---

# 2. Rolling RPM Limiter

## Goal

Guarantee:
- max 5 requests per rolling 60 seconds

## Recommended Method

Use a token bucket or sliding window algorithm.

### Preferred

Sliding window with timestamps.

### Data Structure

```python
request_timestamps = deque()
```

### Logic

Before sending a request:

```python
now = time.time()

# Remove old timestamps
while timestamps and timestamps[0] < now - 60:
    timestamps.popleft()

if len(timestamps) >= 5:
    sleep_until = timestamps[0] + 60
    wait(sleep_until - now)

timestamps.append(now)
```

---

# 3. Daily Request Counter

## Goal

Never exceed:
- 500 requests/day

## Requirements

- UTC reset time
- Persistent storage
- Atomic updates

## Storage Options

Best:
- Redis
- SQLite
- Postgres

Minimum viable:
- JSON state file

## Stored State

```json
{
  "date": "2026-05-20",
  "requests_used": 182
}
```

## Logic

Before request:

```python
if requests_used >= 500:
    reject_or_pause()
```

---

# 4. Daily Token Budget Controller

## Goal

Never exceed:
- 1,000,000 tokens/day

This is usually the most important limiter.

---

# Token Accounting Strategy

## Before Request

Estimate expected token usage.

### Formula

```python
estimated_total =
    prompt_tokens +
    max_expected_completion_tokens
```

Reserve this amount BEFORE sending.

---

## After Response

Adjust using actual usage returned by API.

### Example

```python
actual = response.usage.total_tokens
reserved_delta = actual - reserved

update_budget(actual)
```

---

# Token Safety Buffer

Never allow budget to hit exact zero.

Reserve:
- 5–10% emergency margin

Example:

```python
HARD_LIMIT = 1_000_000
SAFE_LIMIT = 900_000
```

This prevents:
- estimation errors
- retries
- recursive agent loops

---

# 5. Persistent State Layer

## Must Survive

- crashes
- reboots
- container restarts

---

# Recommended Schema

## requests table

```sql
CREATE TABLE usage (
    date TEXT PRIMARY KEY,
    requests_used INTEGER,
    tokens_used INTEGER
);
```

## request logs

```sql
CREATE TABLE request_logs (
    id INTEGER PRIMARY KEY,
    timestamp TEXT,
    tokens INTEGER,
    model TEXT,
    status TEXT
);
```

---

# 6. Scheduler / Queue System

## Goal

Prevent bursts from multi-agent workflows.

### Queue Types

Recommended:
- FIFO with priorities

Priority examples:

| Priority | Type |
|---|---|
| HIGH | User-facing |
| MEDIUM | Tool execution |
| LOW | Background reasoning |

---

# 7. Adaptive Delay Logic

Instead of waiting until the limit is hit, dynamically space requests.

---

## RPM Safe Interval

5 req/minute means:

```text
1 request every 12 seconds
```

### Recommended Strategy

Add spacing:

```python
MIN_INTERVAL = 13 seconds
```

This avoids edge-case clustering.

---

# 8. Retry & Backoff System

## Handle

- 429 errors
- transient failures
- provider instability

---

# Backoff Formula

```python
delay = base * (2 ** retry_count) + jitter
```

Example:

| Retry | Delay |
|---|---|
| 1 | 2s |
| 2 | 4s |
| 3 | 8s |
| 4 | 16s |

---

# 9. Concurrency Protection

If multiple agents run simultaneously:

## DO NOT

Allow each agent to maintain its own counters.

That causes race conditions.

---

## MUST

Use:
- central lock
OR
- atomic Redis operations

---

# Redis Example

```python
INCR requests_today
INCRBY tokens_today estimated_tokens
```

Atomic operations prevent overspending.

---

# 10. Budget-Aware Agent Behavior

The agent itself should adapt as budget decreases.

---

# Suggested Policy Levels

| Remaining Budget | Behavior |
|---|---|
| >70% | Normal |
| 40–70% | Reduce verbosity |
| 20–40% | Disable deep reasoning |
| <20% | Emergency conservation mode |

---

# Conservation Techniques

## Reduce:
- chain-of-thought depth
- retries
- tool loops
- parallel agents
- context size
- completion length

## Enable:
- caching
- summarization
- reuse of prior outputs

---

# 11. Caching Layer (Very Important)

Caching massively reduces waste.

---

# Recommended Cache Targets

Cache:
- embeddings
- repeated prompts
- deterministic tool outputs
- summarizations

---

# Suggested Cache Key

```python
hash(model + prompt + parameters)
```

---

# 12. Monitoring Dashboard

Track:

- requests/minute
- requests/day
- tokens/day
- queue length
- average token/request
- failures
- retry count

---

# Recommended Stack

Simple:
- Prometheus + Grafana

Lightweight:
- SQLite + web dashboard

---

# 13. Hard Shutdown Protection

If remaining budget becomes critically low:

## System Should

- reject nonessential jobs
- stop autonomous loops
- notify operator
- enter read-only mode

---

# 14. Suggested Request Flow

```text
Agent creates task
    ↓
Queue receives task
    ↓
Limiter checks:
    - RPM
    - daily requests
    - daily tokens
    ↓
If safe:
    reserve token estimate
    ↓
Send API request
    ↓
Receive response
    ↓
Adjust actual token count
    ↓
Persist usage
    ↓
Return response
```

---

# Recommended Safety Margins

| Limit | Hard Limit | Recommended Internal Limit |
|---|---|---|
| RPM | 5 | 4 |
| Daily Requests | 500 | 450 |
| Daily Tokens | 1,000,000 | 900,000 |

This gives room for:
- retries
- estimation mistakes
- clock drift
- concurrency spikes

---

# Recommended File Structure

```text
project/
├── agent/
├── limiter/
│   ├── rpm.py
│   ├── token_budget.py
│   ├── request_budget.py
│   └── scheduler.py
├── storage/
│   ├── sqlite.py
│   └── redis.py
├── middleware/
│   └── api_gateway.py
├── monitoring/
├── cache/
└── config/
```

---

# Suggested Enhancements

## Future Improvements

### Predictive Budgeting

Estimate future consumption rate:

```python
projected_daily_usage
```

Then proactively slow the system.

---

### Dynamic Model Selection

When budget low:

Use:
- smaller model
- shorter context
- lower reasoning effort

---

### Tool Cost Weighting

Assign cost scores:

| Tool | Weight |
|---|---|
| Web Search | Medium |
| Long reasoning | High |
| Cache hit | Near zero |

---

# Final Engineering Rules

## Mandatory

- One centralized API gateway
- Persistent counters
- Atomic updates
- Pre-request budget validation
- Token reservation system
- Queue-based throttling

## Forbidden

- Direct API access from agents
- Local per-agent counters
- Reactive-only rate limiting
- Ignoring estimated token usage

---

# Minimal Viable Algorithm

```python
while True:
    task = queue.get()

    wait_for_rpm_slot()

    if daily_requests_exceeded():
        sleep_until_tomorrow()

    estimated = estimate_tokens(task)

    if token_budget_exceeded(estimated):
        reject_task()

    reserve_tokens(estimated)

    response = send_request(task)

    reconcile_actual_tokens(response)

    increment_request_counter()
```

