"""VibeVoice 7B ("Large"): the 1.5B code with the larger checkpoint."""

from __future__ import annotations

from app.core.config import settings
from app.models.vibevoice_1p5b import VibeVoice1p5BModel


class VibeVoice7BModel(VibeVoice1p5BModel):
    model_id = "vibevoice-7b"
    model_name = "VibeVoice TTS 7B"
    hf_repo = "vibevoice/VibeVoice-7B"
    vram_gb_estimate = 20.0
    help_text = (
        "The larger VibeVoice: long-form speech with up to 4 cloned speakers, English and "
        "Chinese. Slow, ~20 GB VRAM."
    )

    def _model_path(self) -> str:
        return settings.VIBEVOICE_7B_MODEL_PATH
