"""FTS5-based full-text search index and grep fallback for the knowledge base.

The index lives at {kb_path}/_search.db (SQLite). The _prefix causes it to be
skipped by list_notes and the grep/glob tools.

The FTS5 table uses the trigram tokenizer, which enables substring matching and
accelerates LIKE/GLOB queries on the raw file content.
"""

from __future__ import annotations

import asyncio
import logging
import re
import sqlite3
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_DB_FILENAME = "_search.db"


def _db_path(kb_path: str) -> Path:
    return Path(kb_path) / _DB_FILENAME


def ensure_index(kb_path: str) -> None:
    """Create the FTS5 table in _search.db if it doesn't already exist."""
    conn = sqlite3.connect(str(_db_path(kb_path)))
    try:
        conn.execute(
            """
            CREATE VIRTUAL TABLE IF NOT EXISTS notes_fts USING fts5(
                title,
                body,
                name UNINDEXED,
                tokenize = "trigram case_sensitive 0",
                detail = 'full',
                columnsize = 1
            )
            """
        )
        conn.commit()
    finally:
        conn.close()


def index_note(kb_path: str, name: str, title: str, body: str) -> None:
    """Insert or replace a note in the FTS5 index (upsert via delete + insert)."""
    ensure_index(kb_path)
    conn = sqlite3.connect(str(_db_path(kb_path)))
    try:
        conn.execute("DELETE FROM notes_fts WHERE name = ?", (name,))
        conn.execute(
            "INSERT INTO notes_fts(title, body, name) VALUES (?, ?, ?)",
            (title, body, name),
        )
        conn.commit()
    finally:
        conn.close()


def remove_from_index(kb_path: str, name: str) -> None:
    """Remove a note from the FTS5 index. No-op if the index doesn't exist."""
    db = _db_path(kb_path)
    if not db.exists():
        return
    conn = sqlite3.connect(str(db))
    try:
        conn.execute("DELETE FROM notes_fts WHERE name = ?", (name,))
        conn.commit()
    finally:
        conn.close()


def _make_fts5_query(query: str, operator: str = "AND") -> str | None:
    """Convert a plain text query to a safe FTS5 MATCH expression.

    Trigram requires at least 3-character substrings, so tokens shorter than 3
    chars are dropped. Returns None if no usable tokens remain.
    """
    tokens = [t for t in re.findall(r"\w+", query) if len(t) >= 3]
    if not tokens:
        return None
    # Deduplicate while preserving order
    seen: set[str] = set()
    unique = [t for t in tokens if not (t.lower() in seen or seen.add(t.lower()))]  # type: ignore[func-returns-value]
    quoted = [f'"{t}"' for t in unique]
    return f" {operator} ".join(quoted)


def search(
    kb_path: str,
    query: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Search the FTS5 index using BM25 ranking.

    Tries AND first (higher precision); falls back to OR if AND yields nothing
    (higher recall). Returns an empty list if the index doesn't exist or the
    query contains no 3+ character tokens.

    Each result dict has: name, title, excerpt, score.
    """
    db = _db_path(kb_path)
    if not db.exists():
        logger.debug("FTS5 index not found at %s, returning empty", db)
        return []

    conn = sqlite3.connect(str(db))
    conn.row_factory = sqlite3.Row
    try:
        for operator in ("AND", "OR"):
            fts_query = _make_fts5_query(query, operator)
            if fts_query is None:
                return []
            try:
                rows = conn.execute(
                    """
                    SELECT name, title,
                           snippet(notes_fts, 1, '**', '**', '...', 48) AS excerpt,
                           bm25(notes_fts, 5.0, 1.0) AS score
                    FROM notes_fts
                    WHERE notes_fts MATCH ?
                    ORDER BY score
                    LIMIT ?
                    """,
                    (fts_query, limit),
                ).fetchall()
                results = [dict(row) for row in rows]
                if results or operator == "OR":
                    logger.debug(
                        "FTS5 search (op=%s, query=%r): %d results", operator, fts_query, len(results)
                    )
                    return results
            except sqlite3.OperationalError as e:
                logger.warning("FTS5 search failed (query=%r): %s", fts_query, e)
                return []
    finally:
        conn.close()

    return []


def rebuild_index(kb_path: str) -> int:
    """Clear and rebuild the FTS5 index by scanning all .md files in the KB.

    Returns the number of notes indexed. Safe to call at any time; existing
    index data is replaced atomically within a single transaction.
    """
    from arara.knowledge.notes import _is_ignored, _load_ignore_patterns, _parse_note

    kb = Path(kb_path)
    ensure_index(kb_path)

    conn = sqlite3.connect(str(_db_path(kb_path)))
    try:
        conn.execute("DELETE FROM notes_fts")

        count = 0
        ignore_patterns = _load_ignore_patterns(kb)
        for path in sorted(kb.glob("**/*.md")):
            if path.name.startswith("_"):
                continue
            if _is_ignored(path, kb, ignore_patterns):
                continue
            try:
                note = _parse_note(path, kb_root=kb)
                name = note["_name"]
                title = note.get("title", name)
                body = note.get("_body", "")
                conn.execute(
                    "INSERT INTO notes_fts(title, body, name) VALUES (?, ?, ?)",
                    (title, body, name),
                )
                count += 1
            except Exception as e:
                logger.warning("Failed to index %s: %s", path, e)

        conn.commit()
        logger.info("Rebuilt FTS5 index: %d notes indexed at %s", count, kb_path)
        return count
    finally:
        conn.close()


async def grep_search(
    kb_path: str,
    query: str,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Search the knowledge base using the system grep command.

    Splits the query into terms, finds .md files containing each term, and
    ranks results by how many terms appear in the file. For use as a fallback
    when FTS5 returns nothing.

    Returns list of {name, title, score, excerpt} dicts, where score is the
    number of query terms found in the file.
    """
    from arara.knowledge.notes import _is_ignored, _load_ignore_patterns, _parse_note

    terms = list({t.lower() for t in re.findall(r"\w+", query) if len(t) >= 2})
    if not terms:
        return []

    kb = Path(kb_path)
    ignore_patterns = _load_ignore_patterns(kb)
    file_scores: dict[str, int] = {}

    for term in terms:
        try:
            proc = await asyncio.create_subprocess_exec(
                "grep", "-r", "-i", "-l",
                "--include=*.md",
                term,
                str(kb),
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            stdout, _ = await proc.communicate()
        except Exception as e:
            logger.warning("grep subprocess failed for term %r: %s", term, e)
            continue

        for line in stdout.decode().splitlines():
            path = Path(line.strip())
            if path.name.startswith("_"):
                continue
            if _is_ignored(path, kb, ignore_patterns):
                continue
            key = str(path)
            file_scores[key] = file_scores.get(key, 0) + 1

    if not file_scores:
        return []

    sorted_files = sorted(file_scores.items(), key=lambda x: x[1], reverse=True)[:limit]

    results = []
    for file_path_str, score in sorted_files:
        path = Path(file_path_str)
        try:
            note = _parse_note(path, kb_root=kb)
            name = note["_name"]
            title = note.get("title", name)
            body = note.get("_body", "")
            excerpt = body[:300].replace("\n", " ").strip()
            if len(body) > 300:
                excerpt += "..."
            results.append({
                "name": name,
                "title": title,
                "score": score,
                "excerpt": excerpt,
            })
        except Exception as e:
            logger.warning("Failed to read note %s: %s", file_path_str, e)

    return results
