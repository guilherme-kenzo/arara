"""MarkdownV2 formatting and message splitting for Telegram."""

from __future__ import annotations

import re

TELEGRAM_MAX_LENGTH = 4096

# Characters that must be escaped in MarkdownV2 (outside code blocks)
_MARKDOWNV2_SPECIAL = re.compile(r"([_*\[\]()~`>#+\-=|{}.!\\])")


def _escape_markdownv2(text: str) -> str:
    """Escape MarkdownV2 special characters outside code blocks."""
    return _MARKDOWNV2_SPECIAL.sub(r"\\\1", text)


def _format_text(text: str) -> str:
    """Escape MarkdownV2 specials while preserving code blocks (``` and `)."""
    parts: list[str] = []
    pos = 0

    # Match fenced code blocks (```...```) and inline code (`...`)
    code_pattern = re.compile(r"(```[\s\S]*?```|`[^`\n]+`)")

    for match in code_pattern.finditer(text):
        start, end = match.span()
        # Escape the text before this code block
        if start > pos:
            parts.append(_escape_markdownv2(text[pos:start]))
        # Keep code block as-is
        parts.append(match.group(0))
        pos = end

    # Escape remaining text after last code block
    if pos < len(text):
        parts.append(_escape_markdownv2(text[pos:]))

    return "".join(parts)


def _split_text(text: str, max_length: int = TELEGRAM_MAX_LENGTH) -> list[str]:
    """Split text into chunks that fit within Telegram's message limit.

    Tries to split on paragraph boundaries first, then falls back to hard split.
    """
    if len(text) <= max_length:
        return [text]

    chunks: list[str] = []
    remaining = text

    while remaining:
        if len(remaining) <= max_length:
            chunks.append(remaining)
            break

        # Try to split on a paragraph boundary (double newline)
        split_pos = remaining.rfind("\n\n", 0, max_length)
        if split_pos > 0:
            chunks.append(remaining[:split_pos])
            remaining = remaining[split_pos + 2:]
            continue

        # Try single newline
        split_pos = remaining.rfind("\n", 0, max_length)
        if split_pos > 0:
            chunks.append(remaining[:split_pos])
            remaining = remaining[split_pos + 1:]
            continue

        # Hard split at max_length
        chunks.append(remaining[:max_length])
        remaining = remaining[max_length:]

    return chunks


def format_for_telegram(text: str) -> list[str]:
    """Format text for Telegram MarkdownV2 and split into sendable chunks.

    Returns a list of strings, each ≤4096 characters.
    """
    formatted = _format_text(text)
    return _split_text(formatted)
