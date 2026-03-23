"""Whisper-based speech-to-text with silence detection."""

from __future__ import annotations

import math
import struct
import tempfile
import time
import wave
from pathlib import Path

import pyaudio
import whisper
from loguru import logger

from agent import cancel


def _find_usb_mic(pa: pyaudio.PyAudio) -> int | None:
    """Return the index of the first non-built-in input device, or None."""
    for i in range(pa.get_device_count()):
        info = pa.get_device_info_by_index(i)
        if info["maxInputChannels"] > 0:
            name = info["name"].lower()
            if "built-in" not in name and "macbook" not in name:
                return i
    return None


def _rms(data: bytes) -> float:
    """Compute RMS of 16-bit PCM audio bytes."""
    count = len(data) // 2
    if count == 0:
        return 0.0
    shorts = struct.unpack(f"{count}h", data)
    return math.sqrt(sum(s**2 for s in shorts) / count)


class WhisperSTT:
    def __init__(self, model_name: str = "base.en") -> None:
        import torch

        if torch.backends.mps.is_available():
            device = "mps"
        elif torch.cuda.is_available():
            device = "cuda"
        else:
            device = "cpu"

        t0 = time.monotonic()
        self.model = whisper.load_model(model_name, device=device)
        elapsed = time.monotonic() - t0
        logger.info(f"Whisper model '{model_name}' loaded on {device} in {elapsed:.1f}s")

        self._pa = pyaudio.PyAudio()
        self._device_index = _find_usb_mic(self._pa)

    def record_until_silence(
        self,
        silence_threshold: int = 500,
        silence_duration: float = 1.5,
        max_duration: float = 30.0,
    ) -> bytes:
        """Record from microphone until silence or max duration."""
        sample_rate = 16000
        chunk_size = 512

        kwargs: dict = dict(
            format=pyaudio.paInt16,
            channels=1,
            rate=sample_rate,
            input=True,
            frames_per_buffer=chunk_size,
        )
        if self._device_index is not None:
            kwargs["input_device_index"] = self._device_index

        stream = self._pa.open(**kwargs)
        logger.info("Recording... (speak now)")

        frames: list[bytes] = []
        silent_chunks = 0
        silence_chunk_limit = int(silence_duration * sample_rate / chunk_size)
        max_chunks = int(max_duration * sample_rate / chunk_size)

        try:
            for _ in range(max_chunks):
                if cancel.is_cancelled():
                    logger.info("Recording cancelled")
                    break
                data = stream.read(chunk_size, exception_on_overflow=False)
                frames.append(data)

                level = _rms(data)
                if level < silence_threshold:
                    silent_chunks += 1
                else:
                    silent_chunks = 0

                if silent_chunks >= silence_chunk_limit and len(frames) > silence_chunk_limit:
                    logger.info("Silence detected, stopping recording")
                    break
        finally:
            stream.stop_stream()
            stream.close()

        total_bytes = b"".join(frames)
        duration = len(total_bytes) / (sample_rate * 2)  # 16-bit = 2 bytes/sample
        logger.info(f"Recorded {duration:.1f}s of audio")
        return total_bytes

    def transcribe(self, audio_bytes: bytes) -> str:
        """Transcribe raw PCM audio bytes using Whisper."""
        tmp_path = None
        try:
            with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as tmp:
                tmp_path = Path(tmp.name)
                with wave.open(tmp.name, "wb") as wf:
                    wf.setnchannels(1)
                    wf.setsampwidth(2)  # 16-bit
                    wf.setframerate(16000)
                    wf.writeframes(audio_bytes)

            result = self.model.transcribe(str(tmp_path))
            text = result["text"].strip()
            logger.info(f"Transcription: {text!r}")
            return text
        finally:
            if tmp_path is not None and tmp_path.exists():
                tmp_path.unlink()

    def listen_and_transcribe(self) -> str:
        """Record audio until silence, then transcribe. Primary entrypoint."""
        audio = self.record_until_silence()
        return self.transcribe(audio)
