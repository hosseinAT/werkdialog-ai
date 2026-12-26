"""WerkDialog AI. Local voice service for a synthetic optical inspection line."""

__version__ = "1.0.0"

import os

os.environ.setdefault("DO_NOT_TRACK", "1")
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("OTEL_SDK_DISABLED", "true")
