"""Link subagent for edge type validation and link creation."""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from agent_loop import Agent, Tool

from arara.agent.factory import create_agent
from arara.knowledge.edges import (
    add_edge_type,
    insert_link,
    load_edge_types,
    validate_edge_type,
)

_PROMPT_PATH = Path(__file__).parent.parent / "prompts" / "linker.md"


# ---------------------------------------------------------------------------
# Subagent-internal tools (thin wrappers around edges.py functions)
# ---------------------------------------------------------------------------


class ReadEdgeTypesInput(BaseModel):
    pass


class ReadEdgeTypesTool(Tool):
    name = "read_edge_types"
    description = "Read the edge type dictionary. Returns all available edge types."
    input_model = ReadEdgeTypesInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self) -> str:
        types = load_edge_types(self.kb_path)
        if not types:
            return "No edge types defined."
        lines = []
        for name, info in types.items():
            lines.append(
                f"- {name} (inverse: {info['inverse']}, "
                f"symmetric: {info.get('symmetric', False)}): {info['description']}"
            )
        return "\n".join(lines)


class AddEdgeTypeInput(BaseModel):
    name: str
    inverse: str
    description: str
    symmetric: bool = False


class AddEdgeTypeTool(Tool):
    name = "add_edge_type"
    description = "Add a new edge type to the dictionary."
    input_model = AddEdgeTypeInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(
        self, name: str, inverse: str, description: str, symmetric: bool = False
    ) -> str:
        # Check if already exists
        types = load_edge_types(self.kb_path)
        if validate_edge_type(types, name):
            return f"Edge type '{name}' already exists."
        add_edge_type(self.kb_path, name, inverse, description, symmetric)
        return f"Edge type '{name}' added (inverse: {inverse})."


class InsertLinkInput(BaseModel):
    source_note: str
    target_note: str
    edge_type: str


class InsertLinkTool(Tool):
    name = "insert_link"
    description = "Insert a link from source note to target note with the given edge type."
    input_model = InsertLinkInput

    def __init__(self, kb_path: str) -> None:
        self.kb_path = kb_path

    async def execute(self, source_note: str, target_note: str, edge_type: str) -> str:
        # Validate edge type exists
        types = load_edge_types(self.kb_path)
        if not validate_edge_type(types, edge_type):
            return (
                f"Error: Edge type '{edge_type}' not found in dictionary. "
                "Use add_edge_type to create it first, or choose an existing type."
            )
        try:
            return insert_link(self.kb_path, source_note, target_note, edge_type)
        except FileNotFoundError as e:
            return str(e)


# ---------------------------------------------------------------------------
# Subagent creation
# ---------------------------------------------------------------------------


def create_linker_subagent(
    user_id: int, kb_path: str
) -> tuple[Agent, list]:
    """Create a link validation subagent.

    Returns (agent, initial_messages) — same pattern as create_agent.
    """
    tools = [
        ReadEdgeTypesTool(kb_path),
        AddEdgeTypeTool(kb_path),
        InsertLinkTool(kb_path),
    ]

    prompt = _PROMPT_PATH.read_text()

    agent, initial_messages = create_agent(
        user_id=user_id,
        role="linker",
        tools=tools,
        system_prompt=prompt,
        max_iterations=5,
    )

    return agent, initial_messages
