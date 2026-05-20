"""
TokenGuard v2 — Context Compression Engine

Reduces token usage by:
1. Truncating message history (keep system + last N messages)
2. Removing duplicate sentences/paragraphs
3. Stripping known verbose sections (skills lists, memory blocks)
4. Compressing tool outputs
"""

from __future__ import annotations

import re
from typing import Any


# Patterns for known verbose sections in agent contexts
_STRIP_PATTERNS = [
    # Hermes skill lists
    re.compile(r"<available_skills>.*?</available_skills>", re.DOTALL | re.IGNORECASE),
    re.compile(r"## Skills \(mandatory\).*?## Available Skills", re.DOTALL),
    # Memory blocks (keep but truncate)
    re.compile(r"## MEMORY.*?\[.*?chars\]", re.DOTALL),
    # Tool availability lists
    re.compile(r"## Tool namespace:.*?Available tools:.*?\n\n", re.DOTALL),
    # Excessive blank lines
    re.compile(r"\n{4,}"),
]


def compress_messages(
    messages: list[dict[str, Any]],
    max_messages: int = 10,
    strip_sections: bool = True,
    dedup: bool = True,
) -> list[dict[str, Any]]:
    """Compress a message list to reduce token usage."""
    result = list(messages)

    # Step 1: Truncate message history
    if len(result) > max_messages:
        system_msgs = [m for m in result if m.get("role") == "system"]
        other_msgs = [m for m in result if m.get("role") != "system"]
        # Keep system + most recent messages
        keep_other = max_messages - len(system_msgs)
        if keep_other > 0:
            result = system_msgs + other_msgs[-keep_other:]
        else:
            result = other_msgs[-max_messages:]

    # Step 2: Strip verbose sections from system messages
    if strip_sections:
        for i, msg in enumerate(result):
            if msg.get("role") == "system" and isinstance(msg.get("content"), str):
                content = msg["content"]
                for pat in _STRIP_PATTERNS:
                    content = pat.sub("", content)
                result[i] = {**msg, "content": content.strip()}

    # Step 3: Deduplicate repeated content
    if dedup:
        for i, msg in enumerate(result):
            if isinstance(msg.get("content"), str):
                result[i] = {**msg, "content": _dedup_text(msg["content"])}

    return result


def _dedup_text(text: str) -> str:
    """Remove duplicate sentences and paragraphs."""
    # Dedup paragraphs
    paragraphs = text.split("\n\n")
    seen: set[str] = set()
    unique_para: list[str] = []
    for p in paragraphs:
        key = p.strip().lower()
        if key and key not in seen:
            seen.add(key)
            unique_para.append(p.strip())
        elif not key:
            unique_para.append("")

    # Dedup sentences within each paragraph
    result: list[str] = []
    for para in unique_para:
        if not para:
            result.append("")
            continue
        sentences = re.split(r'(?<=[.!?])\s+', para)
        seen_sent: set[str] = set()
        unique_sent: list[str] = []
        for s in sentences:
            key = s.strip().lower()
            if key and key not in seen_sent:
                seen_sent.add(key)
                unique_sent.append(s.strip())
        result.append(" ".join(unique_sent))

    return "\n\n".join(result)


def estimate_savings(original: list[dict], compressed: list[dict]) -> dict:
    """Estimate token savings from compression."""
    orig_chars = sum(len(str(m.get("content", ""))) for m in original)
    comp_chars = sum(len(str(m.get("content", ""))) for m in compressed)
    return {
        "original_chars": orig_chars,
        "compressed_chars": comp_chars,
        "chars_saved": orig_chars - comp_chars,
        "pct_saved": round((1 - comp_chars / max(orig_chars, 1)) * 100, 1),
    }
