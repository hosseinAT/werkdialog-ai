"""Download pinned model data from its publisher and verify bytes before use."""

import hashlib
import os
import shutil
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Bundle:
    name: str
    variable: str
    repo: str
    revision: str
    files: dict[str, str]
    prefix: str = ""

    @property
    def directory(self) -> Path:
        return Path(os.getenv(self.variable, str(Path("models") / self.name)))

    def verify(self, filename: str) -> bool:
        file = self.directory / filename
        if not file.is_file():
            return False
        with file.open("rb") as src:
            return hashlib.file_digest(src, "sha256").hexdigest() == self.files[filename]

    def fetch(self, filename: str) -> None:
        if self.verify(filename):
            return
        dest = self.directory / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://huggingface.co/{self.repo}/resolve/{self.revision}/{self.prefix}{filename}"
        with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
            stage = Path(tmp) / "download"
            with urllib.request.urlopen(url, timeout=180) as src, stage.open("wb") as out:
                shutil.copyfileobj(src, out)
            with stage.open("rb") as f:
                if hashlib.file_digest(f, "sha256").hexdigest() != self.files[filename]:
                    raise ValueError(f"Checksum mismatch: {filename}")
            stage.replace(dest)


BASE = Bundle(
    "whisper-base",
    "WD_WHISPER",
    "Systran/faster-whisper-base",
    "ebe41f70d5b6dfa9166e2c581c45c9c0cfc57b66",
    {
        "model.bin": "d01c3014881c9c6f3133c182f3d2887eb6ca1c789a7538c5c007196857a0a6a9",
        "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
        "config.json": "56a6d8110d311f19c8f0471e562832c7527f146b567275bfca59fcf7c184da9a",
        "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
    },
)
SMALL = Bundle(
    "whisper-small",
    "WD_WHISPER_SMALL",
    "Systran/faster-whisper-small",
    "536b0662742c02347bc0e980a01041f333bce120",
    {
        "config.json": "b55496ac7940a7ae47d2c01eab40edfd8701feec1229d9cce3b40014383fb828",
        "model.bin": "3e305921506d8872816023e4c273e75d2419fb89b24da97b4fe7bce14170d671",
        "tokenizer.json": "fb7b63191e9bb045082c79fd742a3106a12c99513ab30df4a0d47fa6cb6fd0ab",
        "vocabulary.txt": "34ce3fe1c5041027b3f8d42912270993f986dbc4bb34cf27f951e34a1e453913",
    },
)


def recognition_model() -> Bundle:
    name = os.getenv("WD_ASR", "base")
    if name not in ("base", "small"):
        raise ValueError("WD_ASR must be base or small")
    return SMALL if name == "small" else BASE


ASR = recognition_model()

EMBED = Bundle(
    "minilm",
    "WD_EMBED",
    "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2",
    "e8f8c211226b894fcb81acc59f3b34ba3efd5f42",
    {
        "config.json": "6300193cb75e01cf80c96decef7187dfb33094d97cc1490b7ead6ff134476e4e",
        "tokenizer.json": "2c3387be76557bd40970cec13153b3bbf80407865484b209e655e5e4729076b8",
        "onnx/model_quint8_avx2.onnx": "98a01d88b7de996cdea58c32ca71208c09968d143798814b2ea09d3439dc334f",
    },
)
VOICE = Bundle(
    "piper",
    "WD_PIPER",
    "rhasspy/piper-voices",
    "6992629d6fdfcf57cbf19cae34e747a532a390f6",
    {
        "de_DE-pavoque-low.onnx": "96cd41fe2303dfe4745422a2580658bdbc5f935b7ee67640a94da7435a502a26",
        "de_DE-pavoque-low.onnx.json": "07d43d8946e869209a12d9b4fd780e3f277fe9afb305c21491a68bd97e01b74f",
    },
    "de/de_DE/pavoque/low/",
)


def prepare() -> None:
    for bundle in (ASR, EMBED, VOICE):
        for file in bundle.files:
            bundle.fetch(file)
        print(bundle.name, "verified")


if __name__ == "__main__":
    prepare()
