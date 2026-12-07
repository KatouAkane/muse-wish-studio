"""Provider-agnostic BYOK interfaces & Zero-API-Fee ChatGPT Plus Co-Producer Bridge.

Note on Scope (per Commercial Architecture Contract):
- Local zero-cost execution + subscription co-producer bridge are fully active out of the box.
- External paid Cloud LLM APIs, Cloud Music APIs (Lyria / MiniMax), and Remote GPU clusters (Colab)
  are strictly clean abstract interfaces + config schemas for future indie commercialization / BYOK.
"""

from __future__ import annotations

import json
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from typing import Any, Protocol

from .models import SectionSpec, WishBlueprint


class TokenMeterHook(Protocol):
    """Optional billing / credit-pack deduction hook for future SaaS or Cloudflare Workers integration."""

    def before_invoke(self, user_token: str, role: str, estimated_units: int) -> bool:
        ...

    def after_invoke(self, user_token: str, role: str, actual_units: int, metadata: dict[str, Any]) -> None:
        ...


@dataclass
class ProviderEndpointConfig:
    provider_id: str = "local_zero_cost"   # local_zero_cost | anthropic_byok | gemini_byok | openai_compat | remote_gpu
    enabled: bool = False
    base_url: str = ""
    api_key_env: str = ""                  # Never store raw secrets in project JSON; reference env or vault
    model_id: str = ""
    effort_tier: str = "medium"
    notes: str = "Interface slot reserved for future BYOK / commercial expansion."

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class CloudLLMInterface(ABC):
    """Clean interface slot for external BYOK LLM providers (Gemini API / Anthropic API / OpenAI-Compatible)."""

    @abstractmethod
    def provider_name(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def is_configured(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def complete_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        effort_tier: str = "medium",
        max_tokens: int = 1800,
    ) -> dict[str, Any]:
        raise NotImplementedError


class CloudMusicAPIInterface(ABC):
    """Clean interface slot for cloud music generation APIs (e.g., Google Lyria 3.5 / RealTime, MiniMax Music)."""

    @abstractmethod
    def engine_id(self) -> str:
        raise NotImplementedError

    @abstractmethod
    def is_configured(self) -> bool:
        raise NotImplementedError

    @abstractmethod
    async def generate_audio(self, blueprint: WishBlueprint, output_wav_path: str) -> dict[str, Any]:
        raise NotImplementedError


class RemoteGPUWorkerInterface(ABC):
    """Clean interface slot for remote GPU render nodes (future Colab / Serverless A100 workers)."""

    @abstractmethod
    def worker_status(self) -> dict[str, Any]:
        raise NotImplementedError

    @abstractmethod
    async def submit_render_job(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise NotImplementedError


class UnconfiguredExternalSlot(CloudLLMInterface, CloudMusicAPIInterface, RemoteGPUWorkerInterface):
    """Default lightweight placeholder confirming external paid APIs/Colab are interface-only until configured."""

    def __init__(self, slot_name: str, protocol_hint: str) -> None:
        self._slot_name = slot_name
        self._protocol_hint = protocol_hint

    def provider_name(self) -> str:
        return self._slot_name

    def engine_id(self) -> str:
        return self._slot_name

    def is_configured(self) -> bool:
        return False

    def worker_status(self) -> dict[str, Any]:
        return {
            "slot": self._slot_name,
            "configured": False,
            "mode": "interface_only",
            "hint": self._protocol_hint,
        }

    async def complete_structured(
        self,
        system_prompt: str,
        user_prompt: str,
        effort_tier: str = "medium",
        max_tokens: int = 1800,
    ) -> dict[str, Any]:
        raise RuntimeError(f"External LLM slot '{self._slot_name}' is interface-only (not enabled).")

    async def generate_audio(self, blueprint: WishBlueprint, output_wav_path: str) -> dict[str, Any]:
        raise RuntimeError(f"Cloud music API slot '{self._slot_name}' is interface-only (not enabled).")

    async def submit_render_job(self, payload: dict[str, Any]) -> dict[str, Any]:
        raise RuntimeError(f"Remote GPU slot '{self._slot_name}' is interface-only (not enabled).")


@dataclass
class PlusCoProducerBridge:
    """Zero-API-Fee compliant bridge for ChatGPT Plus / external web subscriptions.

    Exports a beat-accurate, stress/rhyme-constrained JSON prompt pack that the user can paste
    into ChatGPT Plus (Medium for idiomatic English lyrics, High for Jazz Tritone reharmonization),
    and validates/imports the returned JSON directly onto the DAW timeline without any API key or cookie scraping.
    """

    @staticmethod
    def export_work_order(
        blueprint: WishBlueprint,
        target_section_id: str | None = None,
        task_mode: str = "english_idiomatic_lyrics_and_jazz_voicing",
    ) -> dict[str, Any]:
        sections = [
            s for s in blueprint.sections if (target_section_id is None or s.id == target_section_id)
        ]
        section_constraints = []
        for sec in sections:
            note_counts_per_bar: dict[int, int] = {}
            for n in sec.melody_notes:
                bar_idx = int(float(n.get("beat", 0.0)) // 4)
                note_counts_per_bar[bar_idx] = note_counts_per_bar.get(bar_idx, 0) + 1
            section_constraints.append(
                {
                    "section_id": sec.id,
                    "kind": sec.kind,
                    "bars": sec.bars,
                    "energy": sec.energy,
                    "current_chords": [c.get("symbol", "C") for c in sec.chords],
                    "melody_note_count": len(sec.melody_notes),
                    "notes_per_bar": note_counts_per_bar,
                    "current_lyrics": sec.lyrics_lines,
                }
            )

        recommended_effort = (
            "Medium (natural idiomatic phrasing, avoid over-symmetric AI clichés)"
            if "lyrics" in task_mode
            else "High (strict voice-leading & tritone/extended chord math)"
        )
        prompt_text = (
            "You are co-producing a song in MuseWish Studio.\n"
            f"Recommended ChatGPT Plus Effort Slider: {recommended_effort}\n"
            f"Song Wish: {blueprint.wish_text}\n"
            f"Key & Tempo: {blueprint.key_root} {blueprint.scale_mode}, {blueprint.bpm} BPM, lang={blueprint.language_mode}\n"
            "Rules:\n"
            "1. Keep concrete everyday imagery; NEVER use banned AI clichés (neon lights, shadows in the night, echoes of time, 命运的齿轮, 霓虹闪烁).\n"
            "2. Match syllable/Mora counts to the melody capacity of each section and place stressed English syllables on strong beats (Beats 1 & 3).\n"
            "3. Return ONLY valid JSON matching `patch_schema` below so MuseWish Studio can import it directly.\n\n"
            + json.dumps(
                {
                    "task_mode": task_mode,
                    "section_constraints": section_constraints,
                    "patch_schema": {
                        "sections": [
                            {
                                "section_id": "string (must match section_constraints)",
                                "chord_symbols": ["optional list of updated chord symbols e.g. Fmaj9, E7alt, Am9"],
                                "lyrics_lines": ["updated lyric lines matching bar phrasing"],
                            }
                        ]
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
        return {
            "recommended_model": "ChatGPT Plus Web",
            "recommended_effort": recommended_effort,
            "task_mode": task_mode,
            "prompt_to_copy": prompt_text,
            "section_ids": [s.id for s in sections],
        }

    @staticmethod
    def apply_imported_patch(blueprint: WishBlueprint, patch_payload: dict[str, Any]) -> list[str]:
        """Safely applies an imported JSON patch onto unlocked sections, returning modified section IDs."""
        updated_ids: list[str] = []
        sec_map: dict[str, SectionSpec] = {s.id: s for s in blueprint.sections}
        for item in patch_payload.get("sections", []):
            sid = str(item.get("section_id", ""))
            sec = sec_map.get(sid)
            if not sec or sec.locked:
                continue
            if isinstance(item.get("lyrics_lines"), list) and item["lyrics_lines"]:
                sec.lyrics_lines = [str(line).strip() for line in item["lyrics_lines"] if str(line).strip()]
            if isinstance(item.get("chord_symbols"), list) and item["chord_symbols"]:
                syms = [str(cs).strip() for cs in item["chord_symbols"] if str(cs).strip()]
                for idx, chord_obj in enumerate(sec.chords):
                    chord_obj["symbol"] = syms[idx % len(syms)]
            updated_ids.append(sid)
        return updated_ids
