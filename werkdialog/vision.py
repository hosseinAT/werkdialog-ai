"""OCR for synthetic station labels. Only allowed identifiers leave this module."""

import io
import re
import subprocess
from dataclasses import dataclass

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps, UnidentifiedImageError


@dataclass(frozen=True)
class Scan:
    station: str | None
    contrast: float
    sharpness: float
    reason: str


def example(number: int = 1) -> bytes:
    if number not in (1, 2):
        raise ValueError("Keine solche Station")
    page = Image.new("L", (630, 188), 255)
    pen = ImageDraw.Draw(page)
    pen.text((315, 90), f"AOI-0{number}", font=ImageFont.load_default(size=105), fill=0, anchor="mm")
    out = io.BytesIO()
    page.save(out, format="PNG")
    return out.getvalue()


def identify(raw: bytes) -> Scan:
    try:
        with Image.open(io.BytesIO(raw), formats=["PNG", "JPEG"]) as image:
            if min(image.size) < 40 or image.width * image.height > 4_000_000:
                raise ValueError("Unzulässige Bildgröße")
            gray = ImageOps.exif_transpose(image).convert("L")
            gray.thumbnail((1400, 950))
    except (UnidentifiedImageError, Image.DecompressionBombError, OSError) as exc:
        raise ValueError("PNG oder JPEG erforderlich") from exc
    a = np.asarray(gray, dtype=np.float32)
    contrast = round(float(a.std()), 2)
    lap = 4 * a[1:-1, 1:-1] - a[2:, 1:-1] - a[:-2, 1:-1] - a[1:-1, :-2] - a[1:-1, 2:]
    sharp = round(float(lap.var()), 2)
    if contrast < 18 or sharp < 20:
        return Scan(None, contrast, sharp, "Kontrast oder Schärfe zu gering")
    if float(a.mean()) < 110:
        gray = ImageOps.invert(gray)
    gray = ImageOps.autocontrast(gray)
    if gray.width < 700:
        gray = gray.resize((gray.width * 2, gray.height * 2), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    gray.save(buf, format="PNG")
    try:
        r = subprocess.run(
            [
                "tesseract",
                "stdin",
                "stdout",
                "-l",
                "eng",
                "--psm",
                "7",
                "-c",
                "tessedit_char_whitelist=AOI0123456789-",
            ],
            input=buf.getvalue(),
            capture_output=True,
            timeout=5,
            check=True,
        )
    except (FileNotFoundError, subprocess.SubprocessError) as exc:
        raise RuntimeError("Lokale Texterkennung nicht verfügbar.") from exc
    rawtext = r.stdout.decode(errors="replace").strip().upper()
    found = re.fullmatch(r"A[O0][I1][- ]?[0O]([12])", rawtext)
    if not found:
        return Scan(None, contrast, sharp, "Keine eindeutige Stationskennung")
    return Scan("AOI-0" + found[1], contrast, sharp, "Vorschlag vor Übernahme prüfen")
