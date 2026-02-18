from __future__ import annotations

import asyncio

from pydantic import BaseModel

from agent_loop import Tool


class BashInput(BaseModel):
    command: str


class BashTool(Tool):
    name = "bash"
    description = "Execute a shell command and return its output."
    input_model = BashInput

    def __init__(self, timeout: int = 120, max_output_length: int = 50_000):
        self.timeout = timeout
        self.max_output_length = max_output_length

    async def execute(self, command: str) -> str:
        try:
            proc = await asyncio.create_subprocess_shell(
                command,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout, stderr = await asyncio.wait_for(
                proc.communicate(), timeout=self.timeout
            )
        except asyncio.TimeoutError:
            proc.kill()
            return f"Command timed out after {self.timeout}s"

        output = stdout.decode(errors="replace")
        if stderr:
            output += "\n" + stderr.decode(errors="replace")

        if len(output) > self.max_output_length:
            output = output[: self.max_output_length] + "\n... (output truncated)"

        return output.strip() or "(no output)"
