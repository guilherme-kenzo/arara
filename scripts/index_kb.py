"""Build (or rebuild) the FTS5 search index for a knowledge base.

Scans all .md files in the KB directory and writes _search.db alongside them.
Safe to run at any time — existing index data is replaced atomically.

Usage:
    python scripts/index_kb.py --kb-path data/1/knowledge
    python scripts/index_kb.py --kb-path /mnt/Notes -v
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(_PROJECT_ROOT / "src"))

from arara.knowledge.index import rebuild_index


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build the FTS5 full-text search index for a knowledge base."
    )
    parser.add_argument("--kb-path", required=True, help="Path to the knowledge base directory.")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging.")
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.WARNING,
        format="%(levelname)s %(name)s: %(message)s",
    )

    kb_path = Path(args.kb_path).resolve()
    if not kb_path.is_dir():
        print(f"Error: {kb_path} is not a directory.", file=sys.stderr)
        sys.exit(1)

    print(f"Indexing {kb_path} ...")
    count = rebuild_index(str(kb_path))
    print(f"Done. {count} note(s) indexed at {kb_path / '_search.db'}")


if __name__ == "__main__":
    main()
