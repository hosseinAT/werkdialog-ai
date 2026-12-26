import asyncio
import io
import subprocess

import numpy as np
import pytest
from livekit import rtc
from PIL import Image, ImageOps

from werkdialog.assets import BASE, SMALL, recognition_model
from werkdialog.vision import example, identify
from werkdialog.voice.adapters import PiperTTS, WhisperSTT
from werkdialog.voice.audio import Speech, decode_wav, pcm16, speech, wav
from werkdialog.voice.trunk import provision, provisioning


@pytest.mark.parametrize("rate", [8000, 16000, 22050, 24000, 44100, 48000])
def test_pcm_resampling(rate):
    x = 0.25 * np.sin(np.arange(rate) * 440 * 2 * np.pi / rate)
    y = decode_wav(wav(pcm16(x), rate))
    assert y.shape == (16000,)
    assert 0.24 < np.max(y) < 0.26


@pytest.mark.parametrize(
    "audio",
    [
        b"",
        b"noise",
        wav(bytes(32000), 12000),
        wav(bytes(400), 16000),
        wav(bytes(40000), 16000)[:-20],
        wav(bytes(640000), 16000),
    ],
)
def test_bad_files(audio):
    with pytest.raises(ValueError):
        decode_wav(audio)


def test_silence_and_nan_do_not_trigger_whisper():
    bare = object.__new__(Speech)
    for samples in [np.zeros(16000), np.ones(100), np.full(16000, np.nan), np.ones((2, 16000))]:
        assert bare.recognize(samples) == ""
    assert np.frombuffer(pcm16(np.array([-2, 0, 2])), "<i2").tolist() == [-32768, 0, 32767]


def test_dispatch_scoped_to_single_trunk(monkeypatch):
    cfg = provisioning("lab-only").dispatch_rule
    assert list(cfg.trunk_ids) == ["lab-only"] and cfg.hide_phone_number
    assert cfg.room_config.agents[0].agent_name == "werkdialog"
    assert cfg.rule.dispatch_rule_individual.room_prefix == "werk-"
    with pytest.raises(ValueError):
        provisioning("")
    monkeypatch.setenv("LIVEKIT_URL", "wss://service.invalid")
    with pytest.raises(ValueError):
        asyncio.run(provision())


def test_onnx_model_selection(monkeypatch):
    monkeypatch.setenv("WD_ASR", "base")
    assert recognition_model() == BASE
    monkeypatch.setenv("WD_ASR", "small")
    assert recognition_model() == SMALL
    monkeypatch.setenv("WD_ASR", "unknown")
    with pytest.raises(ValueError):
        recognition_model()


def test_real_livekit_audio_plugins():
    async def stream():
        engine = speech()
        tts = PiperTTS(engine)
        stt = WhisperSTT(engine)
        async with tts.synthesize("Die Beleuchtung ist ausgefallen.") as synth:
            frames = [item.frame async for item in synth]
        assert frames
        rec = await stt.recognize(frames)
        assert "beleuchtung" in rec.alternatives[0].text.lower()
        silence = rtc.AudioFrame.create(16000, 2, 16000)
        assert not (await stt.recognize(silence)).alternatives[0].text
        await tts.aclose()
        await stt.aclose()

    asyncio.run(stream())


def as_png(image):
    buf = io.BytesIO()
    image.save(buf, "PNG")
    return buf.getvalue()


@pytest.mark.parametrize("number", [1, 2])
def test_plate_contrast_polarity(number):
    data = example(number)
    flipped = ImageOps.invert(Image.open(io.BytesIO(data)))
    assert identify(data).station == identify(as_png(flipped)).station == f"AOI-0{number}"


def test_plate_limits():
    for payload in [as_png(Image.new("L", (20, 20))), b"garbage", as_png(Image.new("L", (2010, 2000)))]:
        with pytest.raises(ValueError):
            identify(payload)
    assert identify(as_png(Image.new("L", (320, 90)))).station is None
    with pytest.raises(ValueError):
        example(3)


def test_ocr_fails_closed(monkeypatch):
    monkeypatch.setattr(
        subprocess, "run", lambda *a, **kw: subprocess.CompletedProcess([], 0, b"AOI-02 AOI-01")
    )
    assert identify(example()).station is None

    def missing(*a, **kw):
        raise FileNotFoundError

    monkeypatch.setattr(subprocess, "run", missing)
    with pytest.raises(RuntimeError):
        identify(example())
