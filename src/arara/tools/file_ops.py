from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel

from agent_loop import Tool


class ReadFileInput(BaseModel):
    file_path: str
    offset: int = 0
    limit: int = 2000


class WriteFileInput(BaseModel):
    file_path: str
    content: str


def _is_path_allowed(file_path: str, allowed_dirs: list[str]) -> bool:
    """Check if a file path is within one of the allowed directories."""
    resolved = Path(file_path).resolve()
    for allowed in allowed_dirs:
        if str(resolved).startswith(str(Path(allowed).resolve())):
            return True
    return False


class ReadFileTool(Tool):
    name = "read_file"
    description = "Read a file and return its contents with line numbers."
    input_model = ReadFileInput

    def __init__(self, allowed_dirs: list[str]):
        self.allowed_dirs = allowed_dirs

    async def execute(self, file_path: str, offset: int = 0, limit: int = 2000) -> str:
        if not _is_path_allowed(file_path, self.allowed_dirs):
            return f"Error: Access denied. Path '{file_path}' is outside allowed directories."

        path = Path(file_path)
        if not path.exists():
            return f"Error: File not found: {file_path}"
        if not path.is_file():
            return f"Error: Not a file: {file_path}"

        lines = path.read_text(errors="replace").splitlines()
        selected = lines[offset : offset + limit]
        numbered = [f"{i + offset + 1:>6}\t{line}" for i, line in enumerate(selected)]
        return "\n".join(numbered) if numbered else "(empty file)"


class WriteFileTool(Tool):
    name = "write_file"
    description = "Write content to a file, creating parent directories if needed."
    input_model = WriteFileInput

    def __init__(self, allowed_dirs: list[str]):
        self.allowed_dirs = allowed_dirs

    async def execute(self, file_path: str, content: str) -> str:
        if not _is_path_allowed(file_path, self.allowed_dirs):
            return f"Error: Access denied. Path '{file_path}' is outside allowed directories."

        path = Path(file_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)
        return f"Written to {file_path}"
