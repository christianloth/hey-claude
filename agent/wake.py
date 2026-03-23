"""openWakeWord wake word listener for 'Hey Claude'."""

from __future__ import annotations

import struct
import sys
import threading
import time
from collections.abc import Callable
from pathlib import Path

import numpy as np
import pyaudio
from loguru import logger

# Audio config matching openWakeWord's expected input
SAMPLE_RATE = 16000
CHUNK_SAMPLES = 1280  # 80ms frames as recommended by openWakeWord


def _find_usb_mic(pa: pyaudio.PyAudio) -> int | None:
    """Return the index of the first non-built-in input device, or None."""
    for i in range(pa.get_device_count()):
        info = pa.get_device_info_by_index(i)
        if info["maxInputChannels"] > 0:
            name = info["name"].lower()
            if "built-in" not in name and "macbook" not in name:
                logger.info(f"Selected USB mic: [{i}] {info['name']}")
                return i
    return None


class WakeWordListener:
    def __init__(
        self,
        model_path: str | None,
        callback: Callable[[], None],
        threshold: float = 0.5,
    ) -> None:
        import openwakeword
        from openwakeword.model import Model as OWWModel

        # Download pre-trained models if not already present
        openwakeword.utils.download_models()

        # Load custom model if path to an .onnx file is provided
        if model_path and Path(model_path).exists() and model_path.endswith(".onnx"):
            self._oww = OWWModel(
                wakeword_models=[model_path],
                inference_framework="onnx",
            )
            self._model_name = Path(model_path).stem
            logger.info(f"Loaded custom wake word model: {self._model_name}")
        elif model_path and not model_path.endswith(".onnx"):
            # Pre-trained model name like "hey_jarvis"
            self._oww = OWWModel(
                wakeword_models=[model_path],
                inference_framework="onnx",
            )
            self._model_name = model_path
            logger.info(f"Loaded pre-trained wake word model: {self._model_name}")
        else:
            self._oww = OWWModel(inference_framework="onnx")
            self._model_name = None
            logger.info("Loaded all pre-trained wake word models")

        self._callback = callback
        self._threshold = threshold
        self._running = False
        self._thread: threading.Thread | None = None

        self._pa = pyaudio.PyAudio()
        self._device_index = _find_usb_mic(self._pa)
        if self._device_index is None:
            logger.warning("No USB mic found, falling back to default input device")

        self._stream: pyaudio.Stream | None = None

    def _open_stream(self) -> pyaudio.Stream:
        kwargs: dict = dict(
            format=pyaudio.paInt16,
            channels=1,
            rate=SAMPLE_RATE,
            input=True,
            frames_per_buffer=CHUNK_SAMPLES,
        )
        if self._device_index is not None:
            kwargs["input_device_index"] = self._device_index
        return self._pa.open(**kwargs)

    def _listen_loop(self) -> None:
        retries = 0
        max_retries = 3

        while self._running:
            try:
                if self._stream is None:
                    self._stream = self._open_stream()
                    retries = 0

                pcm = self._stream.read(CHUNK_SAMPLES, exception_on_overflow=False)
                audio_array = np.frombuffer(pcm, dtype=np.int16)

                # Run prediction on the audio frame
                prediction = self._oww.predict(audio_array)

                # Check scores against threshold
                for model_name, score in prediction.items():
                    # If a specific model is loaded, only check that one
                    if self._model_name and model_name != self._model_name:
                        continue
                    if score > self._threshold:
                        logger.info(
                            f"Wake word '{model_name}' detected "
                            f"(score={score:.3f}) at {time.strftime('%H:%M:%S')}"
                        )
                        self._oww.reset()
                        self._callback()
                        break

            except OSError as e:
                retries += 1
                logger.error(f"Audio stream error ({retries}/{max_retries}): {e}")
                if self._stream is not None:
                    try:
                        self._stream.stop_stream()
                        self._stream.close()
                    except Exception:
                        pass
                    self._stream = None

                if retries >= max_retries:
                    logger.critical("Max audio retries exceeded -- re-raising")
                    raise

                time.sleep(5)

    def start(self) -> None:
        """Start listening for the wake word in a daemon thread."""
        if self._running:
            return
        self._running = True
        self._thread = threading.Thread(target=self._listen_loop, daemon=True)
        self._thread.start()
        logger.info("Wake word listener started")

    def stop(self) -> None:
        """Stop listening and release resources."""
        self._running = False
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None

        if self._stream is not None:
            try:
                self._stream.stop_stream()
                self._stream.close()
            except Exception:
                pass
            self._stream = None

        if self._pa is not None:
            self._pa.terminate()

        logger.info("Wake word listener stopped")
