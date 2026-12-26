"""Shared file and telephone audio. Raw audio lives only in memory."""

import io
import math
import threading
import wave
from functools import lru_cache

import numpy as np
from scipy.signal import resample_poly

from werkdialog.assets import ASR, VOICE

RATE = 16000
MAX_SECONDS = 18


def resample(samples: np.ndarray, source: int, target: int) -> np.ndarray:
    if source == target:
        return samples.astype(np.float32, copy=False)
    divisor = math.gcd(source, target)
    return resample_poly(samples.astype(np.float32), target // divisor, source // divisor).astype(
        np.float32
    )


def decode_wav(data: bytes) -> np.ndarray:
    try:
        with wave.open(io.BytesIO(data), "rb") as src:
            rate = src.getframerate()
            n = src.getnframes()
            if (
                src.getnchannels() != 1
                or src.getsampwidth() != 2
                or rate not in {8000, 16000, 22050, 24000, 44100, 48000}
                or not rate // 5 <= n <= rate * MAX_SECONDS
            ):
                raise ValueError("Erwartet wird eine kurze Mono-WAV mit 16 Bit.")
            pcm = src.readframes(n)
            if len(pcm) != 2 * n:
                raise ValueError("Unvollständige Aufnahme.")
    except (wave.Error, EOFError) as exc:
        raise ValueError("Ungültige WAV-Datei.") from exc
    return resample(np.frombuffer(pcm, "<i2").astype(np.float32) / 32768, rate, RATE)


def pcm16(samples: np.ndarray) -> bytes:
    return np.clip(samples * 32768, -32768, 32767).astype("<i2").tobytes()


def wav(pcm: bytes, rate: int) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as dst:
        dst.setnchannels(1)
        dst.setsampwidth(2)
        dst.setframerate(rate)
        dst.writeframes(pcm)
    return buffer.getvalue()


class Speech:
    def __init__(self):
        import onnxruntime as rt

        rt.disable_telemetry_events()
        import json

        from faster_whisper import WhisperModel
        from piper_tts import PiperVoice
        from piper_tts.config import PiperConfig

        self.whisper = WhisperModel(
            str(ASR.directory), device="cpu", compute_type="int8", cpu_threads=3, local_files_only=True
        )
        model = VOICE.directory / "de_DE-pavoque-low.onnx"
        config = PiperConfig.from_dict(json.loads(model.with_suffix(".onnx.json").read_bytes()))
        options = rt.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.voice = PiperVoice(
            session=rt.InferenceSession(str(model), options, providers=["CPUExecutionProvider"]),
            config=config,
        )
        self.rate = config.sample_rate
        self.listening = threading.Lock()
        self.speaking = threading.Lock()

    def recognize(self, samples: np.ndarray) -> str:
        if samples.ndim != 1 or not RATE // 5 <= len(samples) <= MAX_SECONDS * RATE:
            return ""
        if not np.isfinite(samples).all() or np.mean(samples * samples) < 1e-6:
            return ""
        with self.listening:
            segments, _ = self.whisper.transcribe(
                samples,
                language="de",
                beam_size=3,
                temperature=0,
                condition_on_previous_text=False,
                without_timestamps=True,
            )
            return " ".join(
                seg.text.strip()
                for seg in segments
                if seg.no_speech_prob < 0.65 and seg.avg_logprob > -1.2
            ).strip()

    def synthesize(self, text: str) -> bytes:
        from piper_tts import SynthesisConfig

        if not 1 <= len(text) <= 500:
            raise ValueError("Textlänge ungültig.")
        cfg = SynthesisConfig(speaker_id=0, noise_scale=0.25, noise_w_scale=0.25, length_scale=0.98)
        with self.speaking:
            chunks = [chunk.audio_int16_bytes for chunk in self.voice.synthesize(text, syn_config=cfg)]
        if not chunks:
            raise ValueError("Kein Sprachsignal erzeugt.")
        return b"".join(chunks)


@lru_cache(maxsize=1)
def speech() -> Speech:
    return Speech()
