"""MuseWish Studio Audio Subpackage — Offline DSP Synth, Trilingual Vocal Guide, YIN Alchemy & 3-Core Router."""

from .alchemy_ingestor import (
    extract_hum_motif,
    hum_to_blueprint,
    probe_phase2_alchemy_tools,
    yin_pitch_track,
)
from .engine_router import (
    GREEN_ENGINE_CATALOG,
    AudioEngineRouter,
    GreenCommercialEngineSpec,
    LocalGPUModelAdapter,
)
from .offline_synth import (
    DEFAULT_SAMPLE_RATE,
    apply_sidechain_ducking,
    apply_stereo_reverb,
    apply_three_band_eq,
    design_three_band_eq_sos,
    render_blueprint_stems_and_master,
    render_blueprint_to_files,
    verify_sos_pole_stability,
)
from .vocal_guide import (
    EDGE_TTS_VOICE_MAP,
    select_edge_tts_voice,
    synthesize_formant_note,
    synthesize_vocal_guide_stem,
)

__all__ = [
    "DEFAULT_SAMPLE_RATE",
    "design_three_band_eq_sos",
    "verify_sos_pole_stability",
    "apply_three_band_eq",
    "apply_sidechain_ducking",
    "apply_stereo_reverb",
    "render_blueprint_stems_and_master",
    "render_blueprint_to_files",
    "EDGE_TTS_VOICE_MAP",
    "select_edge_tts_voice",
    "synthesize_formant_note",
    "synthesize_vocal_guide_stem",
    "yin_pitch_track",
    "extract_hum_motif",
    "hum_to_blueprint",
    "probe_phase2_alchemy_tools",
    "GREEN_ENGINE_CATALOG",
    "GreenCommercialEngineSpec",
    "LocalGPUModelAdapter",
    "AudioEngineRouter",
]
