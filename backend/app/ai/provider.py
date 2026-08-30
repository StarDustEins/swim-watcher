"""VLM provider seam: the cascade only needs per-crop semantic classification."""

from typing import Protocol

from ..schemas import Detection


class VLMProvider(Protocol):
    name: str

    def classify_crop(self, jpeg: bytes, bbox: list[float] | None) -> Detection | None:
        """Classify a single-person crop. bbox is the person's normalized
        0-1000 box in the full frame (the mock provider uses it to look up
        scripted ground truth). Return None when no verdict is available."""
        ...

    def health(self) -> bool:
        """Best-effort probe of backend availability."""
        ...
