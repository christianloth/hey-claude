"""Push notifications -- Pushcut webhook with macOS osascript fallback."""

from __future__ import annotations

import os
import subprocess

import httpx
from loguru import logger


async def send(message: str) -> None:
    """Send a notification. Uses Pushcut if configured, otherwise macOS notification center."""
    try:
        webhook_url = os.getenv("PUSHCUT_WEBHOOK_URL", "").strip()

        if webhook_url and "pushcut.io" in webhook_url:
            async with httpx.AsyncClient() as client:
                resp = await client.post(
                    webhook_url,
                    json={"text": message[:500]},
                    timeout=10.0,
                )
                if resp.status_code == 200:
                    logger.debug("Pushcut notification sent")
                else:
                    logger.warning(f"Pushcut returned {resp.status_code}")
                    _macos_notify(message)
        else:
            _macos_notify(message)

    except Exception as e:
        logger.debug(f"Notification failed (non-critical): {e}")


def _macos_notify(message: str) -> None:
    """Send a macOS notification center alert via osascript."""
    try:
        safe_msg = message[:300].replace('"', '\\"').replace("'", "\\'")
        subprocess.run(
            [
                "osascript",
                "-e",
                f'display notification "{safe_msg}" with title "Hey Claude"',
            ],
            check=False,
            timeout=5,
        )
    except Exception:
        pass
