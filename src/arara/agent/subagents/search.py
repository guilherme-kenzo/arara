"""Search pipeline for auto-linking notes.

Retrieve mode: handled directly by SearchKnowledgeTool via FTS5 (no agent needed).

Link mode (used by CreateNoteTool after note creation):
  1. FTS5 search finds candidates.
  2. A single LLM call decides which candidates are worth linking and assigns
     edge types.
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from arara.agent.factory import create_agent
from arara.knowledge.edges import (
    add_edge_type,
    insert_link,
    load_edge_types,
)
from arara.knowledge.index import search
from arara.knowledge.notes import read_note

logger = logging.getLogger(__name__)

_PROMPTS_DIR = Path(__file__).parent.parent / "prompts"

_LINK_PROMPT_TEMPLATE = """\
You are deciding which notes to create permanent links FROM a source note.
Favor precision — only link notes that a reader of the source would genuinely need.
Tangential or loosely related notes should NOT be linked. When in doubt, don't link.

## Source note

Title: {source_title}

{source_body}

## Candidate notes (found by full-text search)

{candidates_block}

## Edge type dictionary

{edge_types_str}

For each candidate, decide: is it worth linking from the source note?
If yes, pick the most appropriate edge type from the dictionary above.
If no existing type fits, propose a new one with:
  `new: name_snake_case, inverse_name, description, true/false`

Output your results in this exact format:

RESULTS:
- note-name | edge_type_or_none | One-sentence reason

If no candidates are worth linking, output:

RESULTS:
(none)
"""


# ---------------------------------------------------------------------------
# Parse agent output
# ---------------------------------------------------------------------------


def _parse_results(response: str) -> list[dict]:
    """Extract structured results from the agent's RESULTS: block."""
    results = []
    in_results = False

    for line in response.splitlines():
        stripped = line.strip()

        if stripped.startswith("RESULTS:"):
            in_results = True
            continue

        if in_results and stripped.startswith("- "):
            parts = stripped[2:].split("|", maxsplit=2)
            name = parts[0].strip()
            edge_type = parts[1].strip() if len(parts) > 1 else None
            reason = parts[2].strip() if len(parts) > 2 else ""

            if edge_type and edge_type.lower() in ("none", "edge_type_or_none", ""):
                edge_type = None

            if name and name != "(none)":
                results.append({
                    "name": name,
                    "edge_type": edge_type,
                    "reason": reason,
                })

        elif in_results and stripped and not stripped.startswith("```"):
            if not stripped.startswith("("):
                in_results = False

    return results


# ---------------------------------------------------------------------------
# Kept for backwards compatibility with scripts/relink_notes.py
# ---------------------------------------------------------------------------


def _parse_evaluation(response_text: str) -> dict:
    """Parse the evaluator's structured response."""
    result = {"relevant": False, "edge_type": None, "reason": ""}

    relevant_match = re.search(r"RELEVANT:\s*(yes|no)", response_text, re.IGNORECASE)
    if relevant_match:
        result["relevant"] = relevant_match.group(1).lower() == "yes"

    edge_match = re.search(r"EDGE_TYPE:\s*(.+)", response_text)
    if edge_match:
        result["edge_type"] = edge_match.group(1).strip()

    reason_match = re.search(r"REASON:\s*(.+)", response_text)
    if reason_match:
        result["reason"] = reason_match.group(1).strip()

    return result


# ---------------------------------------------------------------------------
# Link pipeline
# ---------------------------------------------------------------------------


async def run_search_pipeline(
    user_id: int,
    kb_path: str,
    query: str,
    mode: str = "retrieve",
    source_note: str | None = None,
) -> list[dict]:
    """Run the search pipeline for auto-linking after note creation.

    In retrieve mode, callers should use SearchKnowledgeTool (FTS5 directly).
    This function is kept for link mode: FTS5 finds candidates, then a single
    LLM call assigns edge types and filters irrelevant candidates.

    Args:
        user_id: User ID.
        kb_path: Knowledge base path.
        query: Note title + content used as the FTS5 query.
        mode: "retrieve" (pass-through, returns raw FTS5 hits) or "link".
        source_note: When mode="link", the note being linked from.

    Returns:
        List of relevant note dicts with keys: name, edge_type, reason.
    """
    logger.info("Search pipeline: mode=%s, query=%r", mode, query[:200])

    # --- Retrieve mode: just return FTS5 results (no LLM) ---
    if mode == "retrieve":
        return search(kb_path, query)

    # --- Link mode: FTS5 candidates → single LLM call ---
    candidates = search(kb_path, query, limit=15)

    if source_note:
        candidates = [c for c in candidates if c["name"] != source_note]

    if not candidates:
        logger.info("No FTS5 candidates for linking, skipping LLM step")
        return []

    # Read source note for context
    source_title = source_note or "unknown"
    source_body = ""
    if source_note:
        try:
            note = read_note(kb_path, source_note)
            source_title = note.get("title", source_note)
            source_body = note.get("_body", "")[:600]
        except FileNotFoundError:
            pass

    # Build candidates block
    candidate_lines = []
    for c in candidates:
        excerpt = c.get("excerpt", "")
        candidate_lines.append(f"- {c['name']} | {c.get('title', c['name'])} | {excerpt}")
    candidates_block = "\n".join(candidate_lines)

    # Build edge type string
    edge_types = load_edge_types(kb_path)
    edge_types_str = "\n".join(
        f"- {name}: {info['description']}" for name, info in edge_types.items()
    )

    prompt = _LINK_PROMPT_TEMPLATE.format(
        source_title=source_title,
        source_body=source_body,
        candidates_block=candidates_block,
        edge_types_str=edge_types_str,
    )

    agent, messages = create_agent(
        user_id=user_id,
        role="search",
        tools=[],
        system_prompt=prompt,
        max_iterations=2,
    )

    execution = await agent.run_async(
        input="Decide which candidates to link and assign edge types.",
        messages=messages,
    )
    logger.debug("Link agent raw output:\n%s", execution.response)

    results = _parse_results(execution.response)
    logger.info("Link pipeline: %d candidates → %d links", len(candidates), len(results))

    if source_note:
        results = [r for r in results if r["name"] != source_note]

    # Create links and handle new edge type proposals
    for result in results:
        edge_type = result.get("edge_type", "")
        if not edge_type:
            continue

        if edge_type.startswith("new:"):
            parts = [p.strip() for p in edge_type[4:].split(",")]
            if len(parts) >= 3:
                new_name = parts[0]
                new_inverse = parts[1]
                new_desc = parts[2]
                new_symmetric = len(parts) > 3 and parts[3].lower() == "true"
                add_edge_type(kb_path, new_name, new_inverse, new_desc, new_symmetric)
                edge_type = new_name
                result["edge_type"] = edge_type
            else:
                logger.warning("Malformed new edge type proposal: %s", edge_type)
                continue

        try:
            insert_link(kb_path, source_note, result["name"], edge_type)
            logger.info("Linked %s -> %s (%s)", source_note, result["name"], edge_type)
        except Exception as e:
            logger.warning("Failed to link %s -> %s: %s", source_note, result["name"], e)

    return results
