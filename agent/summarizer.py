"""Summarize Claude responses for voice and notification delivery."""

from __future__ import annotations

from pathlib import Path

from loguru import logger


class Summarizer:
    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace

    async def shorten(self, text: str, max_seconds: int = 5) -> str:
        """Summarize a response to fit within a spoken time limit.

        Args:
            text: The full Claude response to summarize.
            max_seconds: Target audio duration in seconds (~2.5 words/sec at 175 wpm).
        """
        # If already short enough, skip the API call
        max_words = int(max_seconds * 2.5)
        if len(text.split()) <= max_words:
            return text

        try:
            from claude_agent_sdk import (
                AssistantMessage,
                ClaudeAgentOptions,
                TextBlock,
                query,
            )

            options = ClaudeAgentOptions(
                model="claude-haiku-4-5",
                effort="low",
                max_turns=1,
                allowed_tools=[],
                cwd=self.workspace,
                max_budget_usd=0.01,
                permission_mode="default",
            )

            prompt = (
                f"Summarize the following in one short sentence (under {max_words} words). "
                f"Be direct, no filler:\n\n{text}"
            )

            parts: list[str] = []
            async for message in query(prompt=prompt, options=options):
                if isinstance(message, AssistantMessage):
                    for block in message.content:
                        if isinstance(block, TextBlock):
                            parts.append(block.text)

            summary = " ".join(parts).strip()
            if summary:
                logger.debug(f"Summarized {len(text)} chars -> {len(summary)} chars")
                return summary

        except Exception as e:
            logger.warning(f"Summarizer failed: {e}, using first sentence fallback")

        # Fallback: first sentence
        return text.split(". ")[0].split("\n")[0][:200]
