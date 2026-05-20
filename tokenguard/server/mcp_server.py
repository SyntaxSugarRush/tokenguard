"""
TokenGuard v2 — MCP Server

Exposes TokenGuard tools via Model Context Protocol.
Works with Claude Code, Cursor, and any MCP-compatible client.

Usage in MCP client config:
{
  "mcpServers": {
    "tokenguard": {
      "command": "python",
      "args": ["-m", "tokenguard.server.mcp_server"]
    }
  }
}
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from typing import Any

from tokenguard.config import load_config
from tokenguard.server.pipeline import RequestPipeline

logger = logging.getLogger("tokenguard.mcp")

# MCP protocol implementation (no external MCP SDK required)
# Uses stdio JSON-RPC 2.0


class MCPServer:
    def __init__(self):
        self.config = load_config()
        self.pipeline = RequestPipeline(self.config)
        self.tools = self._define_tools()

    def _define_tools(self) -> list[dict]:
        return [
            {
                "name": "llm_chat",
                "description": "Send a chat completion request through TokenGuard with budget enforcement, caching, and optimization.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "prompt": {"type": "string", "description": "The user prompt"},
                        "model": {"type": "string", "description": "Model ID (optional, auto-selected based on budget)"},
                        "max_tokens": {"type": "integer", "description": "Max output tokens (capped by budget level)"},
                        "temperature": {"type": "number", "description": "Sampling temperature (0-1)"},
                        "response_format": {"type": "string", "description": '"json" for JSON output'},
                    },
                    "required": ["prompt"],
                },
            },
            {
                "name": "llm_batch",
                "description": "Process multiple items in a single API call. Much more efficient than individual calls.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "task": {"type": "string", "description": "The task instruction"},
                        "items": {"type": "array", "items": {"type": "string"}, "description": "List of items to process"},
                        "model": {"type": "string", "description": "Model ID (optional)"},
                    },
                    "required": ["task", "items"],
                },
            },
            {
                "name": "budget_status",
                "description": "Get current API budget status: requests and tokens used/remaining.",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "budget_update",
                "description": "Update budget limits at runtime.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "daily_tokens": {"type": "integer"},
                        "daily_requests": {"type": "integer"},
                        "rpm": {"type": "integer"},
                    },
                },
            },
            {
                "name": "cache_stats",
                "description": "Get cache statistics: hit rate, size, tokens saved.",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "cache_clear",
                "description": "Clear all caches (L1 memory + L2 disk).",
                "inputSchema": {"type": "object", "properties": {}},
            },
            {
                "name": "usage_report",
                "description": "Get historical usage report.",
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "days": {"type": "integer", "description": "Number of days to report (default 7)"},
                    },
                },
            },
        ]

    async def handle_request(self, request: dict) -> dict | None:
        method = request.get("method")
        req_id = request.get("id")
        params = request.get("params", {})

        try:
            if method == "initialize":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {
                        "protocolVersion": "2024-11-05",
                        "capabilities": {"tools": {}},
                        "serverInfo": {"name": "tokenguard", "version": "2.0.0"},
                    },
                }
            elif method == "tools/list":
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"tools": self.tools},
                }
            elif method == "tools/call":
                result = await self._call_tool(params.get("name"), params.get("arguments", {}))
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "result": {"content": [{"type": "text", "text": result}]},
                }
            elif method == "notifications/initialized":
                return None
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": req_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
        except Exception as e:
            logger.error(f"Error handling {method}: {e}")
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "error": {"code": -32603, "message": str(e)},
            }

    async def _call_tool(self, name: str, args: dict) -> str:
        if name == "llm_chat":
            messages = [{"role": "user", "content": args["prompt"]}]
            result = self.pipeline.process_request(
                messages=messages,
                model=args.get("model"),
                max_tokens=args.get("max_tokens"),
                temperature=args.get("temperature", 0.7),
                response_format=args.get("response_format"),
            )
            if result.get("error"):
                return f"Error: {result.get('reason')}"
            text = result.get("choices", [{}])[0].get("message", {}).get("content", "")
            budget = result.get("budget_status", {})
            return f"{text}\n\n[TokenGuard: budget={budget.get('level')}, tokens_used={budget.get('tokens_pct_used')}%]"

        elif name == "llm_batch":
            task = args["task"]
            items = args["items"]
            numbered = "\n".join([f"{i+1}. {item}" for i, item in enumerate(items)])
            batched = f"{task}\n\n{numbered}\n\nReturn as a JSON array with {len(items)} results."
            messages = [{"role": "user", "content": batched}]
            result = self.pipeline.process_request(
                messages=messages,
                model=args.get("model"),
                response_format="json",
            )
            if result.get("error"):
                return f"Error: {result.get('reason')}"
            text = result.get("choices", [{}])[0].get("message", {}).get("content", "")
            try:
                parsed = json.loads(text)
                return json.dumps(parsed, indent=2)
            except json.JSONDecodeError:
                return text

        elif name == "budget_status":
            status = self.pipeline.get_status()
            b = status["budget"]
            return (
                f"TokenGuard Budget Status\n"
                f"Level: {b['level']}\n"
                f"Requests: {b['requests_used']}/{b['requests_limit']} ({b['requests_remaining']} remaining)\n"
                f"Tokens: {b['tokens_used']:,}/{b['tokens_limit']:,} ({b['tokens_remaining']:,} remaining, {b['tokens_pct_used']}% used)\n"
                f"Max tokens per request: {b['max_tokens_allowed']}\n"
                f"Model tier: {b['model_tier']}"
            )

        elif name == "budget_update":
            if "daily_tokens" in args:
                self.pipeline.limits.daily_tokens = args["daily_tokens"]
                self.pipeline.limits.daily_tokens_internal = int(args["daily_tokens"] * 0.9)
            if "daily_requests" in args:
                self.pipeline.limits.daily_requests = args["daily_requests"]
                self.pipeline.limits.daily_requests_internal = int(args["daily_requests"] * 0.9)
            if "rpm" in args:
                self.pipeline.limits.rpm = args["rpm"]
                self.pipeline.limits.rpm_internal = max(1, int(args["rpm"] * 0.9))
            return "Budget limits updated."

        elif name == "cache_stats":
            stats = self.pipeline.cache.stats()
            return json.dumps(stats, indent=2)

        elif name == "cache_clear":
            self.pipeline.cache.clear()
            return "Cache cleared."

        elif name == "usage_report":
            days = args.get("days", 7)
            report = self.pipeline.state.get_usage_report(days)
            return json.dumps(report, indent=2)

        return f"Unknown tool: {name}"

    async def run(self):
        """Run the MCP server on stdio."""
        logger.info("TokenGuard MCP server starting on stdio")
        while True:
            try:
                line = await asyncio.get_event_loop().run_in_executor(None, sys.stdin.readline)
                if not line:
                    break
                line = line.strip()
                if not line:
                    continue
                request = json.loads(line)
                response = await self.handle_request(request)
                if response is not None:
                    print(json.dumps(response), flush=True)
            except json.JSONDecodeError:
                continue
            except EOFError:
                break
            except Exception as e:
                logger.error(f"MCP server error: {e}")
                break


def run_mcp_server():
    server = MCPServer()
    asyncio.run(server.run())


if __name__ == "__main__":
    run_mcp_server()
