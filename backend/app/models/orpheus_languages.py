"""Orpheus multilingual research checkpoints (gated).

https://huggingface.co/collections/canopylabs/orpheus-multilingual-research-release-67f5894cd16794db163786ba
Each language has its own speaker names, listed on the model card.
"""

from __future__ import annotations

from app.models.base import GenerateRequest
from app.models.orpheus import OrpheusTTSModel


class _OrpheusLanguageModel(OrpheusTTSModel):
    help_text = (
        "Orpheus research checkpoint for one language. Type a speaker name from its model card; "
        "without one the voice varies."
    )

    def _voice(self, request: GenerateRequest) -> str | None:
        return (request.extra.get("speaker") or "").strip() or None


class OrpheusFrench(_OrpheusLanguageModel):
    model_id = "orpheus-3b-fr"
    model_name = "Orpheus 3B French"
    supported_languages = ["fr"]
    hf_repo = "canopylabs/3b-fr-ft-research_release"


class OrpheusGerman(_OrpheusLanguageModel):
    model_id = "orpheus-3b-de"
    model_name = "Orpheus 3B German"
    supported_languages = ["de"]
    hf_repo = "canopylabs/3b-de-ft-research_release"


class OrpheusSpanishItalian(_OrpheusLanguageModel):
    model_id = "orpheus-3b-es-it"
    model_name = "Orpheus 3B Spanish and Italian"
    supported_languages = ["es", "it"]
    hf_repo = "canopylabs/3b-es_it-ft-research_release"


class OrpheusMandarin(_OrpheusLanguageModel):
    model_id = "orpheus-3b-zh"
    model_name = "Orpheus 3B Mandarin"
    supported_languages = ["zh"]
    hf_repo = "canopylabs/3b-zh-ft-research_release"


class OrpheusKorean(_OrpheusLanguageModel):
    model_id = "orpheus-3b-ko"
    model_name = "Orpheus 3B Korean"
    supported_languages = ["ko"]
    hf_repo = "canopylabs/3b-ko-ft-research_release"


class OrpheusHindi(_OrpheusLanguageModel):
    model_id = "orpheus-3b-hi"
    model_name = "Orpheus 3B Hindi"
    supported_languages = ["hi"]
    hf_repo = "canopylabs/3b-hi-ft-research_release"
