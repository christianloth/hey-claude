"""Global cancellation via Escape key -- stops current TTS, STT, or Claude task."""

from __future__ import annotations

import asyncio
import subprocess
import threading

from loguru import logger

# Global cancel event -- any module can check this
_cancel = threading.Event()
_active = threading.Event()  # set only when a prompt is being processed

# Reference to the current async task so we can cancel it
_current_task: asyncio.Task | None = None
_current_say_process: subprocess.Popen | None = None
_lock = threading.Lock()


def is_cancelled() -> bool:
    return _cancel.is_set()


def is_active() -> bool:
    return _active.is_set()


def set_active(active: bool) -> None:
    """Mark whether a prompt is currently being processed."""
    if active:
        _active.set()
    else:
        _active.clear()


def request_cancel() -> None:
    """Called when Escape is pressed. Only acts once per active prompt."""
    if not _active.is_set():
        return
    _active.clear()
    logger.info("Cancel requested (Escape pressed)")
    _cancel.set()

    # Kill any running 'say' process
    with _lock:
        if _current_say_process is not None:
            try:
                _current_say_process.kill()
            except Exception:
                pass

    # Cancel the current async task (Claude runner)
    if _current_task is not None and not _current_task.done():
        _current_task.cancel()

    # Announce cancellation via say (short, non-blocking)
    threading.Thread(
        target=lambda: subprocess.run(["say", "-r", "200", "Cancelling"], check=False),
        daemon=True,
    ).start()


def reset() -> None:
    """Clear the cancel flag for the next operation."""
    _cancel.clear()


def set_current_task(task: asyncio.Task | None) -> None:
    global _current_task
    _current_task = task


def set_say_process(proc: subprocess.Popen | None) -> None:
    global _current_say_process
    with _lock:
        _current_say_process = proc


def start_listener() -> None:
    """Start the global Escape key listener in a background thread."""
    try:
        from pynput import keyboard

        def on_press(key: keyboard.Key | keyboard.KeyCode, injected: bool) -> None:
            if key == keyboard.Key.esc:
                request_cancel()

        listener = keyboard.Listener(on_press=on_press, daemon=True)
        listener.start()
        logger.info("Escape key listener started (press Esc to cancel current operation)")
    except Exception as e:
        logger.warning(f"Could not start keyboard listener: {e}")
