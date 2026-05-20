"""
TokenGuard v2 — OpenAI-Compatible HTTP Proxy Server

Drop-in replacement for any OpenAI-compatible endpoint.
Agents just change base_url to http://localhost:9100/v1

Also exposes budget and health endpoints.
"""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from tokenguard.config import load_config
from tokenguard.server.pipeline import RequestPipeline

logger = logging.getLogger("tokenguard.server")

# Global pipeline instance
_pipeline: RequestPipeline | None = None


def get_pipeline() -> RequestPipeline:
    if _pipeline is None:
        raise RuntimeError("Pipeline not initialized")
    return _pipeline


# --- Pydantic models ---

class ChatMessage(BaseModel):
    role: str
    content: str


class ChatCompletionRequest(BaseModel):
    model: str | None = None
    messages: list[ChatMessage]
    max_tokens: int | None = None
    temperature: float = 0.7
    response_format: dict | None = None
    stream: bool = False


class BudgetUpdateRequest(BaseModel):
    daily_tokens: int | None = None
    daily_requests: int | None = None
    rpm: int | None = None


# --- App ---

@asynccontextmanager
async def lifespan(app: FastAPI):
    global _pipeline
    config = load_config()
    _pipeline = RequestPipeline(config)
    logger.info("TokenGuard proxy started")
    yield
    if _pipeline:
        _pipeline.close()
    logger.info("TokenGuard proxy stopped")


app = FastAPI(
    title="TokenGuard v2",
    description="API Budget Enforcement & Token Optimization Proxy",
    version="2.0.0",
    lifespan=lifespan,
)


@app.get("/health")
async def health():
    return {"status": "ok", "service": "tokenguard-v2"}


@app.get("/budget/status")
async def budget_status():
    """Get current budget status."""
    pipeline = get_pipeline()
    return pipeline.get_status()


@app.post("/budget/update")
async def budget_update(req: BudgetUpdateRequest):
    """Update budget limits at runtime."""
    pipeline = get_pipeline()
    if req.daily_tokens:
        pipeline.limits.daily_tokens = req.daily_tokens
        pipeline.limits.daily_tokens_internal = int(req.daily_tokens * 0.9)
    if req.daily_requests:
        pipeline.limits.daily_requests = req.daily_requests
        pipeline.limits.daily_requests_internal = int(req.daily_requests * 0.9)
    if req.rpm:
        pipeline.limits.rpm = req.rpm
        pipeline.limits.rpm_internal = max(1, int(req.rpm * 0.9))
    return pipeline.get_status()


@app.get("/cache/stats")
async def cache_stats():
    return get_pipeline().cache.stats()


@app.post("/cache/clear")
async def cache_clear():
    get_pipeline().cache.clear()
    return {"status": "cleared"}


@app.get("/v1/models")
async def list_models():
    """List available models (passthrough)."""
    return {
        "object": "list",
        "data": [
            {"id": "gpt-4", "object": "model", "created": 0, "owned_by": "tokenguard"},
            {"id": "gpt-4-turbo", "object": "model", "created": 0, "owned_by": "tokenguard"},
            {"id": "gpt-3.5-turbo", "object": "model", "created": 0, "owned_by": "tokenguard"},
            {"id": "claude-sonnet-4", "object": "model", "created": 0, "owned_by": "tokenguard"},
            {"id": "qwen3-coder:480b", "object": "model", "created": 0, "owned_by": "tokenguard"},
            {"id": "deepseek/deepseek-v4-flash:free", "object": "model", "created": 0, "owned_by": "tokenguard"},
        ],
    }


@app.post("/v1/chat/completions")
async def chat_completions(req: ChatCompletionRequest):
    """OpenAI-compatible chat completions endpoint with full TokenGuard pipeline."""
    pipeline = get_pipeline()

    messages = [{"role": m.role, "content": m.content} for m in req.messages]

    result = pipeline.process_request(
        messages=messages,
        model=req.model,
        max_tokens=req.max_tokens,
        temperature=req.temperature,
        response_format=req.response_format,
    )

    if result.get("error"):
        return JSONResponse(
            status_code=429,
            content={
                "error": {
                    "message": result.get("reason", "Request blocked by budget enforcement"),
                    "type": "budget_exceeded",
                    "budget": result.get("budget_status", {}),
                }
            },
        )

    usage = result.get("usage", {})
    response = {
        "id": f"tokenguard-{id(result)}",
        "object": "chat.completion",
        "created": int(__import__("time").time()),
        "model": result.get("model", req.model or "unknown"),
        "choices": result.get("choices", []),
        "usage": {
            "prompt_tokens": usage.get("prompt_tokens", 0),
            "completion_tokens": usage.get("completion_tokens", 0),
            "total_tokens": usage.get("total_tokens", 0),
        },
    }

    if result.get("cached"):
        response["cached"] = True

    return response


def run_server(host: str = "127.0.0.1", port: int = 9100):
    """Run the proxy server."""
    import uvicorn
    uvicorn.run(app, host=host, port=port, log_level="info")


if __name__ == "__main__":
    run_server()
