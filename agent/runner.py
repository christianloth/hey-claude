"""Claude Code CLI executor -- runs prompts via the `claude` command."""

from __future__ import annotations

import asyncio
import shutil
from pathlib import Path

from loguru import logger


class ClaudeRunner:
    def __init__(self, settings: dict) -> None:
        self.workspace = Path(settings["workspace_dir"]).expanduser()
        self.workspace.mkdir(parents=True, exist_ok=True)
        self.max_turns = settings.get("max_turns", 15)
        self.permission_mode = settings.get("permission_mode", "bypassPermissions")

        self.claude_bin = shutil.which("claude") or "claude"
        logger.info(
            f"ClaudeRunner initialized -- workspace: {self.workspace}, "
            f"claude: {self.claude_bin}"
        )

    async def run(self, prompt: str) -> str:
        """Execute a prompt via the `claude` CLI and return the text response."""
        cmd = [
            self.claude_bin,
            "-p", prompt,
            "--output-format", "text",
            "--max-turns", str(self.max_turns),
            "--permission-mode", self.permission_mode,
        ]

        logger.info(f"Running claude CLI: max_turns={self.max_turns}")
        logger.debug(f"Prompt: {prompt!r}")

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=self.workspace,
            )

            stdout, stderr = await proc.communicate()
            response = stdout.decode().strip()

            if proc.returncode != 0:
                err = stderr.decode().strip()
                logger.error(f"claude CLI exited {proc.returncode}: {err}")
                return err or "Claude ran into an error. Check logs/agent.log."

            logger.info(f"Claude response ({len(response)} chars)")
            return response

        except FileNotFoundError:
            logger.critical(
                f"claude CLI not found at {self.claude_bin!r}. "
                "Is Claude Code installed and on PATH?"
            )
            return "Claude Code CLI not found. Is it installed?"
        except Exception as e:
            logger.exception(f"ClaudeRunner error: {e}")
            return "I ran into an error. Check logs/agent.log."
