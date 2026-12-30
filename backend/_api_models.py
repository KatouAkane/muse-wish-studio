"""Shared MuseWish HTTP request contracts for the workbench and MCP clients."""

from __future__ import annotations

from typing import Any, Literal
from pydantic import BaseModel, Field
from studio_core.audio import DEFAULT_SAMPLE_RATE


# ----------------------------------------------------------------------
# Pydantic Request Contracts (Fact-First API Spec for M4 Web DAW & M5 MCP)
# ----------------------------------------------------------------------


class WishRequest(BaseModel):
    character_profile: dict | None = None
    wish_text: str = Field(..., min_length=1, max_length=2000, description="Natural-language song wish.")
    time_sig: Literal["4/4", "3/4", "6/8"] = "4/4"
    use_byok_playwright: bool = Field(False,strict=True)
    lyrics_draft: str = Field("", max_length=16000)
    genre_pack_id: str | None = Field(default=None, description="Optional `.musepack.json` id; auto-inferred if omitted.")
    language_mode: Literal["zh", "ja", "en", "zh_en", "ja_en"] = Field(default="zh")
    vocal_gender: Literal["female", "male", "instrumental"] = Field(default="female")
    mood_x: float = Field(default=0.62, ge=0.0, le=1.0, description="0=dark/deep .. 1=bright/shimmering")
    mood_y: float = Field(default=0.58, ge=0.0, le=1.0, description="0=calm/intimate .. 1=energetic/driving")
    bpm_override: int | None = Field(default=None, ge=48, le=220)
    key_override: str | None = Field(default=None, max_length=8)
    game_loop_mode: bool = Field(default=False)
    style_dna_id: str | None = Field(default=None, description="Optional saved StyleDNA persona id.")
    form_preset: str | None = Field(default=None, description="sketch_45s | standard_3m15s | epic_5m30s | game_loop_64b")
    target_duration_seconds: float | None = Field(default=None, ge=30.0, le=600.0)
    cover_strength: float | None = Field(default=None, ge=0.0, le=1.0)
    generate_variants: bool = Field(default=True, description="Generate A/B/C blind-test variants.")
    auto_render: bool = Field(default=False, description="Immediately render Core 1 audio & run 5-Gate QA.")
    engine_mode: str = Field(default="symbolic_whitebox")
    sample_rate: int = Field(default=DEFAULT_SAMPLE_RATE, ge=8000, le=96000)
    project_id: str | None = Field(default=None, description="Optional custom project_id.")


class LocalRewishRequest(BaseModel):
    target_section_id: str = Field(..., min_length=1)
    rewish_instruction: str = Field(..., min_length=1, max_length=1000)
    new_lyrics_lines: list[str] | None = None
    new_chord_symbols: list[str] | None = None
    energy_delta: float | None = Field(default=None, ge=-0.8, le=0.8)
    expected_revision: int | None = Field(default=None, ge=1)
    repair_source: Literal["manual_edit", "auto_repair"] = Field(default="manual_edit")


class RerollTrackRequest(BaseModel):
    track_name: str = Field(..., min_length=1, max_length=40)
    section_id: str | None = None
    seed_salt: str | None = None
    expected_revision: int | None = Field(default=None, ge=1)


class ProsodyFixRequest(BaseModel):
    rhyme_edit: bool = False
    section_id: str | None = Field(default=None, description="If omitted, processes all unlocked sections.")
    lyrics_lines: list[str] | None = Field(default=None, description="Optional updated lyrics for target section.")
    apply_fix: bool = Field(default=True, description="True: auto-repair tone/Mora/stress conflicts; False: audit only.")
    expected_revision: int | None = Field(default=None, ge=1)
    repair_source: Literal["manual_edit", "auto_repair"] = Field(default="manual_edit")


class PatternSyncRequest(BaseModel):
    section_id: str = Field(..., min_length=1)
    track_name: str = Field("vocal", min_length=1, max_length=80)
    preview: bool = False
    direction: Literal["dsl_to_notes", "notes_to_dsl"] = Field(default="dsl_to_notes")
    pattern_dsl: str | None = None
    melody_notes: list[dict[str, Any]] | None = None
    expected_revision: int | None = Field(default=None, ge=1)


class BlueprintUpdateRequest(BaseModel):
    expected_revision: int | None = Field(default=None, ge=1)
    active_variant: Literal["A", "B", "C"] | None = None
    engine_mode: str | None = None
    blueprint: dict[str, Any] | None = None
    title: str | None = None
    bpm: int | None = Field(default=None, ge=48, le=220)
    key_root: str | None = None
    scale_mode: str | None = None
    language_mode: Literal["zh", "ja", "en", "zh_en", "ja_en"] | None = None
    vocal_gender: Literal["female", "male", "instrumental"] | None = None
    mood_x: float | None = Field(default=None, ge=0.0, le=1.0)
    mood_y: float | None = Field(default=None, ge=0.0, le=1.0)
    game_loop_mode: bool | None = None
    master_preset: str | None = None
    automation_lanes: dict | None = None
    lora_id: str | None = None
    lora_strength: float | None = Field(None,ge=0,le=1)
    ambience_texture: str | None = None
    form_preset: str | None = None
    cover_strength: float | None = Field(default=None, ge=0.0, le=1.0)
    tracks_mix: list[dict[str, Any]] | None = None
    sections: list[dict[str, Any]] | None = None
    section_locks: dict[str, bool] | None = None


class PlusBridgeRequest(BaseModel):
    action: Literal["export", "import"] = Field(default="export")
    target_section_id: str | None = None
    task_mode: str = Field(default="english_idiomatic_lyrics_and_jazz_voicing")
    patch_payload: dict[str, Any] | str | None = None
    expected_revision: int | None = Field(default=None, ge=1)


class RenderRequest(BaseModel):
    remix_revision: int | None = Field(default=None, ge=1)
    auto_split_stems: bool = True
    engine_mode: str = Field(default="symbolic_whitebox")
    repaint_section_id: str = Field("", max_length=80)
    voice_id: str = Field("", max_length=80)
    sample_rate: int = Field(default=DEFAULT_SAMPLE_RATE, ge=8000, le=96000)
    prefer_edge_tts: bool = Field(default=False)
    fallback_to_whitebox: bool = Field(default=True)
    run_qa: bool = Field(default=True)


class ExportRequest(BaseModel):
    create_zip: bool = Field(default=True)
    sample_rate: int = Field(default=DEFAULT_SAMPLE_RATE, ge=8000, le=96000)
    engine_mode: str | None = Field(default=None)


class ProjectMeta(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    expected_revision: int | None = Field(None, ge=1)


class DuplicateRequest(BaseModel):
    title: str | None = Field(None, min_length=1, max_length=200)
    expected_revision: int | None = Field(None, ge=1)


class TrackPatch(BaseModel, extra="forbid"):
    expected_revision: int | None = Field(None, ge=1)
    label: str | None = Field(None, max_length=100)
    role: str | None = Field(None, max_length=40)
    instrument: str | None = Field(None, min_length=1, max_length=100)
    gain_db: float | None = Field(None, ge=-100, le=24)
    pan: float | None = Field(None, ge=-1, le=1)
    mute: bool | None = None
    solo: bool | None = None
    eq_low_db: float | None = Field(None, ge=-24, le=24)
    eq_mid_db: float | None = Field(None, ge=-24, le=24)
    eq_high_db: float | None = Field(None, ge=-24, le=24)
    reverb_send: float | None = Field(None, ge=0, le=1)
    sidechain_duck: float | None = Field(None, ge=0, le=1)
    comp_amount: float | None = Field(None, ge=0, le=1)
    deesser_amount: float | None = Field(None, ge=0, le=1)
    reverb_predelay_ms: float | None = Field(None, ge=0, le=250)
    vocal_pocket_duck: float | None = Field(None, ge=0, le=1)
    active_sections: list[str] | None = None


class SectionPatch(BaseModel, extra="forbid"):
    expected_revision: int | None = Field(None, ge=1)
    kind: str | None = Field(None, max_length=64)
    label: str | None = Field(None, max_length=100)
    bars: int | None = Field(None, ge=1, le=512)
    energy: float | None = Field(None, ge=0.05, le=1.0)
    key_offset_semitones: int | None = Field(None, ge=-6, le=6)
    locked: bool | None = None
    has_drum_fill: bool | None = None
    chords: list[dict[str, Any]] | None = None
    melody_notes: list[dict[str, Any]] | None = None
    bass_notes: list[dict[str, Any]] | None = None
    arp_notes: list[dict[str, Any]] | None = None
    track_notes: dict[str, list[dict[str, Any]]] | None = None
    drum_grid: dict[str, list[int]] | None = None
    drum_fill_grid: dict[str, list[int]] | None = None
    lyrics_lines: list[str] | None = None
    comping_style: str | None = None
    lyric_tokens: list[dict[str, Any]] | None = None
    pattern_dsl: str | None = None


class GPUIdlePolicyUpdateRequest(BaseModel):
    idle_unload_sec: float = Field(ge=0.0, le=86400.0)


class UIFocusReportRequest(BaseModel):
    project_id: str | None = None
    active_section_id: str | None = None
    active_tab: str | None = None


class DirectorCommandRequest(BaseModel):
    themes: dict[str,str] | None = None
    rhyme: str | None = None
    hook: list[int] | None = None
    comping_style: str | None = None
    technique: str | None = None
    instruction: str | None = None
    project_id: str = Field(default="active", min_length=1, max_length=80)
    action: str | None = None
    actions: list[dict[str, Any]] | None = None
    track_name: str | None = None
    instrument: str | None = None
    role: str | None = None
    label: str | None = None
    gain_db: float | None = None
    pan: float | None = None
    mute: bool | None = None
    solo: bool | None = None
    eq_low_db: float | None = None
    eq_mid_db: float | None = None
    eq_high_db: float | None = None
    reverb_send: float | None = None
    sidechain_duck: float | None = None
    active_sections: list[str] | None = None
    section_id: str | None = None
    after_section_id: str | None = None
    new_section_id: str | None = None
    kind: str | None = None
    bars: int | None = None
    energy: float | None = None
    key_offset_semitones: int | None = None
    key_offset_delta: int | None = None
    direction: int | None = None
    chord_symbols: list[str] | None = None
    lyrics_lines: list[str] | None = None
    form_preset: str | None = None
    target_duration_seconds: float | None = None
    focus_tab: str | None = None
    summary: str | None = None
    auto_audition: bool = True
    auto_render: bool = False
    sample_rate: int = Field(default=DEFAULT_SAMPLE_RATE, ge=8000, le=96000)
    expected_revision: int | None = Field(default=None, ge=1)
    source: str = Field(default="agy_copilot", max_length=40)
