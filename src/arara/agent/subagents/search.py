"""Search pipeline: single-agent search + relevance evaluation."""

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
from arara.tools.knowledge import ListNotesTool, ReadNoteTool
from arara.tools.search_helpers import GlobFilesTool, GrepFilesTool

logger = logging.getLogger(__name__)

_PROMPTS_DIR = Path(__file__).parent.parent / "prompts"

# Mode-specific instruction blocks injected into the prompt template
_RETRIEVE_MODE_INSTRUCTIONS = """\
## Mode: retrieve

You are searching for notes relevant to a user query. **Favor recall** — include any note that could plausibly \
help the user understand, act on, or contextualize the query. When in doubt, include it; the caller can handle \
extra results. Err on the side of finding more rather than fewer notes."""

_LINK_MODE_INSTRUCTIONS = """\
## Mode: link

You are finding notes to create permanent edges FROM a source note. **Favor precision** — only include notes with \
strong, specific relevance. Ask: "Would a person reading the source note genuinely need this note to understand, \
act on, or contextualize it?" Tangential or loosely related notes should be excluded. Your default answer should \
be "no link."

For each relevant note, select the most appropriate edge type from the dictionary below. If no existing type fits, \
propose a new one using the format: `new: name, inverse, description, symmetric`"""

_EDGE_TYPE_INSTRUCTIONS_TEMPLATE = """\
## Edge Type Dictionary

{edge_types_str}

For the `edge_type` field in RESULTS, use one of the types above or propose a new one with: \
`new: name_snake_case, inverse_name, description, true/false`"""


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
            # Parse: "- note-name | edge_type | reason"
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
            # Non-empty, non-list line after RESULTS: means we've left the block
            if not stripped.startswith("("):
                in_results = False

    return results


# ---------------------------------------------------------------------------
# Keep _parse_evaluation for relink_notes.py compatibility
# ---------------------------------------------------------------------------


def _parse_evaluation(response_text: str) -> dict:
    """Parse the evaluator's structured response.

    Kept for backwards compatibility with scripts/relink_notes.py.
    """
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
# Build system prompt from template
# ---------------------------------------------------------------------------


def _build_search_prompt(mode: str, kb_path: str) -> str:
    """Build the search agent system prompt with mode and edge type info."""
    template = (_PROMPTS_DIR / "search.md").read_text()

    if mode == "link":
        mode_instructions = _LINK_MODE_INSTRUCTIONS
        edge_types = load_edge_types(kb_path)
        edge_types_str = "\n".join(
            f"- {name}: {info['description']}" for name, info in edge_types.items()
        )
        edge_type_instructions = _EDGE_TYPE_INSTRUCTIONS_TEMPLATE.format(
            edge_types_str=edge_types_str
        )
    else:
        mode_instructions = _RETRIEVE_MODE_INSTRUCTIONS
        edge_type_instructions = (
            "For the `edge_type` field in RESULTS, use `none` (retrieve mode does not assign edge types)."
        )

    return template.replace(
        "{{mode_instructions}}", mode_instructions
    ).replace(
        "{{edge_type_instructions}}", edge_type_instructions
    )


# ---------------------------------------------------------------------------
# High-level search pipeline
# ---------------------------------------------------------------------------


async def run_search_pipeline(
    user_id: int,
    kb_path: str,
    query: str,
    mode: str = "retrieve",
    source_note: str | None = None,
) -> list[dict]:
    """Run the search pipeline: a single agent searches, reads, and judges relevance.

    Args:
        user_id: User ID.
        kb_path: Knowledge base path.
        query: Search query or note content.
        mode: "retrieve" for context retrieval, "link" for auto-linking.
        source_note: When mode="link", the note being linked from.

    Returns:
        List of relevant note dicts with keys: name, edge_type, reason.
    """
    logger.info("Search pipeline started: mode=%s, query=%r", mode, query[:200])

    # Build prompt and create agent
    system_prompt = _build_search_prompt(mode, kb_path)

    tools = [
        GrepFilesTool(kb_path),
        GlobFilesTool(kb_path),
        ReadNoteTool(kb_path),
        ListNotesTool(kb_path),
    ]

    agent, messages = create_agent(
        user_id=user_id,
        role="search",
        tools=tools,
        system_prompt=system_prompt,
        max_iterations=12,
    )

    # Run agent
    execution = await agent.run_async(input=query, messages=messages)

    logger.debug("Search agent raw output:\n%s", execution.response)

    # Parse results
    results = _parse_results(execution.response)
    logger.info("Parsed %d results: %s", len(results), [r["name"] for r in results])

    # Remove the source note itself from results
    if source_note:
        results = [r for r in results if r["name"] != source_note]

    if not results:
        logger.info("No relevant results, returning empty")
        return []

    # In link mode, create links and handle new edge type proposals
    if mode == "link" and source_note:
        for result in results:
            edge_type = result.get("edge_type", "")
            if not edge_type:
                continue

            # Handle new edge type proposals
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
