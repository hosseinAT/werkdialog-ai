"""LiveKit Agents plugins backed by the same offline models as the web service."""

import asyncio
import logging
from typing import Any
from uuid import uuid4

import numpy as np
from livekit import rtc
from livekit.agents import DEFAULT_API_CONNECT_OPTIONS, APIConnectOptions, stt, tts

from werkdialog.voice.audio import RATE, Speech, resample


class WhisperSTT(stt.STT):
    def __init__(self, models: Speech):
        super().__init__(capabilities=stt.STTCapabilities(streaming=False, interim_results=False))
        self.models = models

    async def _recognize_impl(
        self, buffer: Any, *, language: Any = None, conn_options: APIConnectOptions
    ) -> stt.SpeechEvent:
        frame = rtc.combine_audio_frames(buffer) if isinstance(buffer, list) else buffer
        data = np.frombuffer(frame.data, dtype="<i2").astype(np.float32) / 32768
        if frame.num_channels > 1:
            data = data.reshape((-1, frame.num_channels)).mean(axis=1)
        text = await asyncio.to_thread(self.models.recognize, resample(data, frame.sample_rate, RATE))
        logging.info("asr samples=%d rate=%d characters=%d", len(data), frame.sample_rate, len(text))
        return stt.SpeechEvent(
            type=stt.SpeechEventType.FINAL_TRANSCRIPT,
            request_id=uuid4().hex,
            alternatives=[stt.SpeechData(language="de", text=text)],
        )


class PiperStream(tts.ChunkedStream):
    def __init__(self, provider: "PiperTTS", text: str, options: APIConnectOptions):
        self.provider = provider
        self.text_value = text
        super().__init__(tts=provider, input_text=text, conn_options=options)

    async def _run(self, output_emitter: tts.AudioEmitter) -> None:
        models = self.provider.models
        pcm = await asyncio.to_thread(models.synthesize, self.text_value)
        output_emitter.initialize(
            request_id=uuid4().hex, sample_rate=models.rate, num_channels=1, mime_type="audio/pcm"
        )
        output_emitter.push(pcm)


class PiperTTS(tts.TTS):
    def __init__(self, models: Speech):
        super().__init__(
            capabilities=tts.TTSCapabilities(streaming=False), sample_rate=models.rate, num_channels=1
        )
        self.models = models

    def synthesize(
        self, text: str, *, conn_options: APIConnectOptions = DEFAULT_API_CONNECT_OPTIONS
    ) -> tts.ChunkedStream:
        return PiperStream(self, text, conn_options)
