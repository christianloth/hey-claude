"""Text-to-speech engine -- Kokoro (local) with macOS 'say' fallback."""

from __future__ import annotations

import subprocess
import time

import numpy as np
import sounddevice as sd
from loguru import logger

from agent import cancel


class TTSEngine:
    def __init__(self, engine: str = "kokoro") -> None:
        self._engine = engine
        self._pipeline = None

        if engine == "kokoro":
            self._init_kokoro()

        logger.info(f"TTS engine active: {self._engine}")

    def _init_kokoro(self) -> None:
        """Initialize the Kokoro TTS pipeline locally."""
        try:
            t0 = time.monotonic()
            from kokoro import KPipeline

            self._pipeline = KPipeline(lang_code="a")  # American English
            elapsed = time.monotonic() - t0
            logger.info(f"Kokoro TTS pipeline loaded in {elapsed:.1f}s")
        except Exception as e:
            logger.warning(f"Kokoro TTS failed to initialize: {e}, falling back to macOS 'say'")
            self._engine = "say"
            self._pipeline = None

    def speak(self, text: str) -> None:
        """Speak the given text aloud. Aborts if cancel is requested."""
        if not text or not text.strip():
            return
        if cancel.is_cancelled():
            return

        if self._engine == "kokoro" and self._pipeline is not None:
            self._speak_kokoro(text)
        else:
            self._speak_say(text)

    def _speak_kokoro(self, text: str) -> None:
        """Speak via local Kokoro TTS pipeline."""
        try:
            audio_segments: list[np.ndarray] = []
            for _gs, _ps, audio in self._pipeline(text, voice="af_heart", speed=1.0):
                if cancel.is_cancelled():
                    return
                audio_segments.append(audio)

            if not audio_segments:
                logger.warning("Kokoro produced no audio, falling back to 'say'")
                self._speak_say(text)
                return

            full_audio = np.concatenate(audio_segments)
            sd.play(full_audio, samplerate=24000, blocking=False)
            # Poll so we can abort on cancel
            while sd.get_stream().active:
                if cancel.is_cancelled():
                    sd.stop()
                    return
                sd.sleep(50)

        except Exception as e:
            logger.error(f"Kokoro TTS failed: {e}, falling back to 'say'")
            self._speak_say(text)

    def _speak_say(self, text: str) -> None:
        """Speak via macOS built-in 'say' command."""
        truncated = text[:500]
        try:
            proc = subprocess.Popen(["say", "-r", "175", truncated])
            cancel.set_say_process(proc)
            proc.wait(timeout=60)
            cancel.set_say_process(None)
        except subprocess.TimeoutExpired:
            proc.kill()
            logger.warning("macOS 'say' timed out")
        except Exception as e:
            logger.error(f"macOS 'say' failed: {e}")
        finally:
            cancel.set_say_process(None)
