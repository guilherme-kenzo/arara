"""Manual test script for the search pipeline.

Usage:
    python -m scripts.test_search --kb-path /mnt/Notes --query "python async patterns"
    python -m scripts.test_search --kb-path /mnt/Notes --query "some note content" --mode link --source-note my-note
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

DEFAULT_CONFIG = _PROJECT_ROOT / "config" / "config.yaml"
DEFAULT_MODELS = _PROJECT_ROOT / "config" / "models.yaml"


async def run(
    kb_path: str,
    query: str,
    mode: str,
    source_note: str | None,
    dry_run: bool,
) -> None:
    from arara.agent.subagents.search import run_search_pipeline

    print(f"Mode: {mode}")
    print(f"Query: {query[:200]}")
    if source_note:
        print(f"Source note: {source_note}")
    print("---")

    results = await run_search_pipeline(
        user_id=1,
        kb_path=kb_path,
        query=query,
        mode="retrieve" if dry_run else mode,  # dry-run skips link insertion by using retrieve mode
        source_note=source_note,
    )

    if not results:
        print("No relevant results found.")
        return

    print(f"Found {len(results)} relevant note(s):\n")
    for r in results:
        edge = f" [{r['edge_type']}]" if r.get("edge_type") else ""
        print(f"  - {r['name']}{edge}")
        if r.get("reason"):
            print(f"    {r['reason']}")
    print()

    if dry_run and mode == "link":
        print("(dry-run: no links were created)")


def main():
    parser = argparse.ArgumentParser(description="Test the search pipeline against a knowledge base.")
    parser.add_argument("--kb-path", required=True, help="Path to the knowledge base directory.")
    parser.add_argument("--query", required=True, help="Search query text.")
    parser.add_argument("--mode", choices=["retrieve", "link"], default="retrieve", help="Search mode (default: retrieve).")
    parser.add_argument("--source-note", default=None, help="Source note name (required for link mode).")
    parser.add_argument("--config", default=str(DEFAULT_CONFIG), help="Path to config.yaml.")
    parser.add_argument("--models", default=str(DEFAULT_MODELS), help="Path to models.yaml.")
    parser.add_argument("--dry-run", action="store_true", help="In link mode, show results without creating links.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    load_models_config(args.models)
    load_app_config(args.config)

    kb_path = str(Path(args.kb_path).resolve())
    if not Path(kb_path).is_dir():
        print(f"Error: {kb_path} is not a directory.", file=sys.stderr)
        sys.exit(1)

    if args.mode == "link" and not args.source_note:
        print("Error: --source-note is required for link mode.", file=sys.stderr)
        sys.exit(1)

    asyncio.run(run(kb_path, args.query, args.mode, args.source_note, args.dry_run))


if __name__ == "__main__":
    main()
