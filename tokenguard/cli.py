"""
TokenGuard v2 — CLI Entry Point

Usage:
    tokenguard start          # Start the HTTP proxy server
    tokenguard status         # Show budget status
    tokenguard chat "Hello"   # Quick chat test
    tokenguard cache stats    # Cache statistics
    tokenguard cache clear    # Clear cache
    tokenguard report         # Usage report
    tokenguard mcp            # Start MCP server on stdio
"""

from __future__ import annotations

import argparse
import json
import logging
import sys

from tokenguard.config import load_config
from tokenguard.server.pipeline import RequestPipeline

logging.basicConfig(level=logging.INFO, format="[%(asctime)s] %(levelname)s %(name)s: %(message)s")
logger = logging.getLogger("tokenguard.cli")


def cmd_start(args):
    """Start the HTTP proxy server."""
    from tokenguard.server.http_proxy import run_server
    config = load_config()
    host = config.get("proxy", {}).get("host", "127.0.0.1")
    port = config.get("proxy", {}).get("port", 9100)
    print(f"TokenGuard v2 proxy starting on {host}:{port}")
    print(f"Budget: {config.get('budget', {})}")
    run_server(host, port)


def cmd_status(args):
    """Show budget status."""
    config = load_config()
    pipeline = RequestPipeline(config)
    status = pipeline.get_status()
    b = status["budget"]
    print(f"TokenGuard v2 Status")
    print(f"  Level: {b['level']}")
    print(f"  Requests: {b['requests_used']}/{b['requests_limit']} ({b['requests_remaining']} remaining)")
    print(f"  Tokens: {b['tokens_used']:,}/{b['tokens_limit']:,} ({b['tokens_remaining']:,} remaining, {b['tokens_pct_used']}% used)")
    print(f"  Max tokens/request: {b['max_tokens_allowed']}")
    print(f"  Model tier: {b['model_tier']}")
    print(f"  Cache L1: {status['cache']['l1_size']} entries, {status['cache']['l1_hit_rate']}% hit rate")
    pipeline.close()


def cmd_chat(args):
    """Quick chat test."""
    config = load_config()
    pipeline = RequestPipeline(config)
    messages = [{"role": "user", "content": args.prompt}]
    result = pipeline.process_request(
        messages=messages,
        model=args.model,
        max_tokens=args.max_tokens,
    )
    if result.get("error"):
        print(f"Error: {result.get('reason')}", file=sys.stderr)
        sys.exit(1)
    text = result.get("choices", [{}])[0].get("message", {}).get("content", "")
    print(text)
    pipeline.close()


def cmd_cache(args):
    """Cache operations."""
    config = load_config()
    pipeline = RequestPipeline(config)
    if args.action == "stats":
        stats = pipeline.cache.stats()
        print(json.dumps(stats, indent=2))
    elif args.action == "clear":
        pipeline.cache.clear()
        print("Cache cleared.")
    pipeline.close()


def cmd_report(args):
    """Usage report."""
    config = load_config()
    pipeline = RequestPipeline(config)
    report = pipeline.state.get_usage_report(args.days)
    print(f"Usage Report (last {args.days} days)")
    print(f"{'Date':<12} {'Requests':>10} {'Tokens':>12}")
    print("-" * 36)
    for row in report:
        print(f"{row['date']:<12} {row['requests']:>10,} {row['tokens']:>12,}")
    pipeline.close()


def cmd_mcp(args):
    """Start MCP server on stdio."""
    from tokenguard.server.mcp_server import run_mcp_server
    run_mcp_server()


def main():
    parser = argparse.ArgumentParser(description="TokenGuard v2 — API Budget Enforcement & Token Optimization")
    subparsers = parser.add_subparsers(dest="command")

    # start
    subparsers.add_parser("start", help="Start the HTTP proxy server")

    # status
    subparsers.add_parser("status", help="Show budget status")

    # chat
    chat_parser = subparsers.add_parser("chat", help="Quick chat test")
    chat_parser.add_argument("prompt", help="Prompt text")
    chat_parser.add_argument("--model", "-m", help="Model ID")
    chat_parser.add_argument("--max-tokens", "-t", type=int, help="Max tokens")

    # cache
    cache_parser = subparsers.add_parser("cache", help="Cache operations")
    cache_parser.add_argument("action", choices=["stats", "clear"])

    # report
    report_parser = subparsers.add_parser("report", help="Usage report")
    report_parser.add_argument("--days", "-d", type=int, default=7)

    # mcp
    subparsers.add_parser("mcp", help="Start MCP server on stdio")

    args = parser.parse_args()

    commands = {
        "start": cmd_start,
        "status": cmd_status,
        "chat": cmd_chat,
        "cache": cmd_cache,
        "report": cmd_report,
        "mcp": cmd_mcp,
    }

    if args.command in commands:
        commands[args.command](args)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
