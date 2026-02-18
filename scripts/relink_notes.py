"""Batch auto-linker: iterate all notes in a knowledge base and create edges.

Usage:
    python -m scripts.relink_notes --kb-path data/1/knowledge
    python -m scripts.relink_notes --kb-path /mnt/Notes --dry-run
    python -m scripts.relink_notes --kb-path data/1/knowledge --config config/config.yaml --models config/models.yaml
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
from pathlib import Path

# Ensure project root is on sys.path so we can import arara
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "src"))

from arara.config import load_app_config, load_models_config
from arara.knowledge.edges import get_links, insert_link, load_edge_types, add_edge_type
from arara.knowledge.notes import list_notes, read_note
from arara.agent.factory import create_model_adaptor
from arara.config import get_model_for_role
from arara.agent.subagents.search import _parse_evaluation

from agent_loop.execution import Message

logger = logging.getLogger(__name__)

DEFAULT_CONFIG = _PROJECT_ROOT / "config" / "config.yaml"
DEFAULT_MODELS = _PROJECT_ROOT / "config" / "models.yaml"


async def evaluate_pair(
    adaptor,
    evaluator_prompt: str,
    edge_types_str: str,
    source_note: dict,
    candidate_note: dict,
) -> dict | None:
    """Evaluate whether source and candidate should be linked.

    Returns evaluation dict if relevant, None otherwise.
    """
    source_title = source_note.get("title", source_note["_name"])
    source_body = source_note.get("_body", "")
    cand_title = candidate_note.get("title", candidate_note["_name"])
    cand_body = candidate_note.get("_body", "")

    input_text = f"## {source_title}\n{source_body}"

    prompt = (
        f"{evaluator_prompt}\n\n"
        f"## Edge Type Dictionary\n{edge_types_str}\n\n"
        f"## Mode: link\n\n"
        f"## Input Text\n{input_text}\n\n"
        f"## Candidate Note: {cand_title}\n{cand_body}"
    )

    messages = [Message(role="user", content=prompt)]

    try:
        response = await adaptor.call(messages=messages, tools=[])
        evaluation = _parse_evaluation(response.content)
    except Exception as e:
        logger.warning("Evaluator failed for %s -> %s: %s", source_title, cand_title, e)
        return None

    if evaluation["relevant"]:
        return {
            "source": source_note["_name"],
            "target": candidate_note["_name"],
            "edge_type": evaluation.get("edge_type"),
            "reason": evaluation.get("reason", ""),
        }
    return None


async def relink_all(
    kb_path: str,
    dry_run: bool = False,
    max_edges: int = 4,
) -> list[dict]:
    """Iterate all note pairs and create edges where relevant.

    Returns list of links created (or that would be created in dry-run mode).
    """
    evaluator_prompt = (
        "You are a knowledge graph evaluator. Your default answer is \"no link.\" "
        "Only keep candidates with strong, specific relevance.\n\n"
        "You will receive an input text and a candidate note. Decide:\n\n"
        "1. **Is this note relevant?** The bar: \"Would a person reading the input genuinely "
        "need this note to understand, act on, or contextualize it?\" Tangential relevance is NOT enough.\n\n"
        "2. **If relevant and mode is \"link\":** Select the appropriate edge type from the dictionary. "
        "If no existing type fits, propose a new one with: name (snake_case), inverse, description, symmetric (true/false).\n\n"
        "3. **If relevant and mode is \"retrieve\":** Simply mark as relevant.\n\n"
        "Respond in this exact format:\n"
        "```\n"
        "RELEVANT: yes/no\n"
        "EDGE_TYPE: <type_name or \"new: name, inverse, description, symmetric\">\n"
        "REASON: <one sentence>\n"
        "```\n\n"
        "If not relevant, only include:\n"
        "```\n"
        "RELEVANT: no\n"
        "REASON: <one sentence>\n"
        "```"
    )

    edge_types = load_edge_types(kb_path)
    edge_types_str = "\n".join(
        f"- {name}: {info['description']}" for name, info in edge_types.items()
    )

    model_config = get_model_for_role("evaluator")
    adaptor = create_model_adaptor(model_config)

    notes = list_notes(kb_path)
    total_notes = len(notes)

    if total_notes < 2:
        print(f"Only {total_notes} note(s) found — nothing to link.")
        return []

    # Read full content for all notes upfront
    full_notes: list[dict] = []
    for n in notes:
        try:
            full = read_note(kb_path, n["name"])
            full_notes.append(full)
        except FileNotFoundError:
            continue

    total_pairs = total_notes * (total_notes - 1)
    print(f"Found {total_notes} notes, evaluating {total_pairs} directed pairs...")

    created_links: list[dict] = []
    evaluated = 0

    for i, source in enumerate(full_notes):
        source_name = source["_name"]
        source_title = source.get("title", source_name)

        # Get existing links to skip already-linked pairs
        existing_targets = {link["target"] for link in get_links(kb_path, source_name)}

        candidates = [c for c in full_notes if c["_name"] != source_name and c["_name"] not in existing_targets]
        if not candidates:
            evaluated += total_notes - 1
            print(f"[{i + 1}/{total_notes}] {source_title}: all already linked, skipping")
            continue

        print(f"[{i + 1}/{total_notes}] {source_title}: evaluating {len(candidates)} candidates...")

        for candidate in candidates:
            evaluated += 1
            result = await evaluate_pair(
                adaptor, evaluator_prompt, edge_types_str, source, candidate
            )

            if result is None:
                continue

            edge_type = result["edge_type"]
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
                    if not dry_run:
                        add_edge_type(kb_path, new_name, new_inverse, new_desc, new_symmetric)
                    edge_type = new_name
                    # Refresh edge types string for subsequent evaluations
                    edge_types = load_edge_types(kb_path) if not dry_run else edge_types
                    edge_types_str = "\n".join(
                        f"- {name}: {info['description']}" for name, info in edge_types.items()
                    )
                else:
                    logger.warning("Malformed new edge type proposal: %s", edge_type)
                    continue

            result["edge_type"] = edge_type

            if dry_run:
                print(f"  [DRY RUN] Would link: {result['source']} -> {result['target']} ({edge_type}) — {result['reason']}")
            else:
                msg = insert_link(kb_path, result["source"], result["target"], edge_type, max_edges=max_edges)
                print(f"  {msg} — {result['reason']}")

            created_links.append(result)

    # Skip count for already-linked pairs we didn't evaluate
    skipped = total_pairs - evaluated - len([c for s in full_notes for c in full_notes if c["_name"] != s["_name"] and c["_name"] in {l["target"] for l in get_links(kb_path, s["_name"])}])

    print(f"\nDone. {'Would create' if dry_run else 'Created'} {len(created_links)} links across {total_notes} notes.")
    return created_links


def main():
    parser = argparse.ArgumentParser(description="Batch auto-link all notes in a knowledge base.")
    parser.add_argument("--kb-path", required=True, help="Path to the knowledge base directory.")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="Path to config.yaml.")
    parser.add_argument("--models", default=str(DEFAULT_MODELS), help="Path to models.yaml.")
    parser.add_argument("--dry-run", action="store_true", help="Evaluate without creating links.")
    parser.add_argument("--max-edges", type=int, default=4, help="Max outgoing edges per note (default: 4).")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    # Load configs
    load_models_config(args.models)
    load_app_config(args.config)

    kb_path = str(Path(args.kb_path).resolve())
    if not Path(kb_path).is_dir():
        print(f"Error: {kb_path} is not a directory.", file=sys.stderr)
        sys.exit(1)

    asyncio.run(relink_all(kb_path, dry_run=args.dry_run, max_edges=args.max_edges))


if __name__ == "__main__":
    main()
