"""Core data contracts for MuseWish Studio (100% MIT Clean-Room)."""

from __future__ import annotations

import math
import hashlib
import json
from copy import deepcopy
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from typing import Any


LIMITS = {"volume": (0, 1.5), "pan": (-1, 1), "filter_cutoff": (180, 18000), "reverb_send": (0, 1)}


def validate_lanes(lanes):
    if not isinstance(lanes, dict) or len(lanes) > 25:
        raise ValueError("Invalid automation lanes")
    for name, params in lanes.items():
        if not isinstance(name, str) or not name or not isinstance(params, dict):
            raise ValueError("Invalid automation track")
        for key, points in params.items():
            if key not in LIMITS or not isinstance(points, list) or len(points) > 4096:
                raise ValueError("Invalid automation parameter")
            lo, hi = LIMITS[key]
            last = -1
            for p in points:
                if (not isinstance(p, dict) or set(p) != {"beat", "value"}
                        or not all(type(v) in (int, float) and abs(v)<=100000 and math.isfinite(v) for v in p.values())
                        or not 0 <= p["beat"] <= 100000 or p["beat"] <= last or not lo <= p["value"] <= hi):
                    raise ValueError("Automation points must be bounded and strictly increasing")
                last = p["beat"]
    return lanes


def compute_blueprint_hash(blueprint: WishBlueprint) -> str:
    # Encoding is synchronous and read-only. Keep the usual isolated note
    # copies when a dictionary is returned to an editor or another caller.
    payload = json.dumps(blueprint.to_dict(copy_notes=False), ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def validate_chord_bar(bar_value: Any, *, field_name: str = "bar") -> int:
    """Validates that a chord `bar` field is a non-negative integer (rejects bools, strings, negatives)."""
    if isinstance(bar_value, bool) or not isinstance(bar_value, int):
        raise ValueError(f"Chord '{field_name}' must be a non-negative integer, got {type(bar_value).__name__}.")
    if bar_value < 0:
        raise ValueError(f"Chord '{field_name}' must be >= 0, got {bar_value}.")
    return bar_value


def validate_section_chords(chords: list[Any]) -> list[dict[str, Any]]:
    """Validates chord objects on write/ingest, enforcing non-negative integer `bar`."""
    if not isinstance(chords, list):
        raise ValueError("Section 'chords' must be a list.")
    validated: list[dict[str, Any]] = []
    for idx, ch in enumerate(chords):
        if not isinstance(ch, dict):
            raise ValueError(f"Chord entry at index {idx} must be an object.")
        item = dict(ch)
        if "bar" in item and item["bar"] is not None:
            item["bar"] = validate_chord_bar(item["bar"])
        else:
            item["bar"] = idx
        validated.append(item)
    return validated


def validate_blueprint_strict(blueprint: "WishBlueprint") -> None:
    """Validates user-supplied/persisted blueprint fields (including chord `bar` integrity)."""
    for sec in blueprint.sections:
        sec.chords = validate_section_chords(sec.chords)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


TECHNIQUES = ("natural", "airy", "chest_belt", "falsetto")
GLIDES = ("none", "scoop", "fall_off", "portamento")
COMPING = ("auto", "sustained_pad", "piano_arpeggio", "guitar_fingerpick",
           "guitar_strum", "funk_syncopated", "power_drive")
MASTER_PRESETS = ("studio_warm", "airy_streaming", "punchy_band", "lofi_analog")


def choice(value, options):
    if value not in options:
        raise ValueError(f"Expected one of {options}")
    return value


def bounded(value, upper=1):
    value = float(value)
    if not 0 <= value <= upper:
        raise ValueError(f"Expected 0..{upper}")
    return value


@dataclass
class LyricToken:
    text: str
    lang: str = "zh"              # "zh" | "ja" | "en"
    phonetic: str = ""            # pinyin | romaji mora | IPA/stress
    tone_or_stress: int = 0       # zh: 1..4 (0=neutral); ja: 0/1 pitch accent; en: 0/1/2 lexical stress
    beat_start: float = 0.0
    duration_beats: float = 1.0
    midi_pitch: int = 60
    prosody_ok: bool = True
    issue_hint: str = ""
    candidates: list[str] = field(default_factory=list)
    phonetic_override: str = ""
    technique: str = "natural"
    melisma: bool = False
    pitch_glide: str = "none"
    vibrato_depth: float = -1.0
    breath_before: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {**vars(self), "candidates": self.candidates.copy()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "LyricToken":
        return cls(
            text=str(data.get("text", "")),
            lang=str(data.get("lang", "zh")),
            phonetic=str(data.get("phonetic", "")),
            tone_or_stress=int(data.get("tone_or_stress", 0)),
            beat_start=float(data.get("beat_start", 0.0)),
            duration_beats=float(data.get("duration_beats", 1.0)),
            midi_pitch=int(data.get("midi_pitch", 60)),
            prosody_ok=bool(data.get("prosody_ok", True)),
            issue_hint=str(data.get("issue_hint", "")),
            phonetic_override=str(data.get("phonetic_override", "")),
            technique=choice(data.get("technique", "natural"), TECHNIQUES),
            melisma=bool(data.get("melisma")),
            pitch_glide=choice(data.get("pitch_glide", "none"), GLIDES),
            vibrato_depth=-1.0 if data.get("vibrato_depth", -1) == -1 else bounded(data["vibrato_depth"]),
            breath_before=bool(data.get("breath_before")),
            candidates=list(data.get("candidates", [])),
        )


MAX_DYNAMIC_TRACKS = 24

INFERRED_ROLE_BY_TRACK_NAME: dict[str, str] = {
    "vocal": "vocal",
    "harmony": "harmony",
    "lead_solo": "lead_solo",
    "chords": "chords",
    "rhythm": "rhythm",
    "strings_pad": "pad",
    "pad": "pad",
    "bass": "bass",
    "sub_layer": "bass",
    "drums": "drums",
    "perc_fx": "perc",
    "perc": "perc",
    "arp": "arp",
}


def infer_track_role(name: str, explicit_role: str = "") -> str:
    role = (explicit_role or "").strip().lower()
    if role:
        return role
    low = (name or "").strip().lower()
    if low in INFERRED_ROLE_BY_TRACK_NAME:
        return INFERRED_ROLE_BY_TRACK_NAME[low]
    for prefix, mapped in (
        ("vocal", "vocal"),
        ("harm", "harmony"),
        ("solo", "lead_solo"),
        ("lead", "lead_solo"),
        ("chord", "chords"),
        ("rhythm", "rhythm"),
        ("gtr", "rhythm"),
        ("string", "pad"),
        ("pad", "pad"),
        ("brass", "pad"),
        ("bass", "bass"),
        ("sub", "bass"),
        ("drum", "drums"),
        ("perc", "perc"),
        ("arp", "arp"),
        ("pluck", "arp"),
    ):
        if prefix in low:
            return mapped
    return "custom"


@dataclass
class TrackMixSpec:
    name: str                     # vocal | harmony | lead_solo | chords | rhythm | strings_pad | bass | drums | perc_fx | arp | custom_*
    label: str
    instrument: str
    gain_db: float = 0.0
    pan: float = 0.0              # -1.0 (L) .. +1.0 (R)
    mute: bool = False
    solo: bool = False
    eq_low_db: float = 0.0
    eq_mid_db: float = 0.0
    eq_high_db: float = 0.0
    reverb_send: float = 0.20     # 0.0 .. 1.0
    sidechain_duck: float = 0.22  # 0.0 .. 1.0 (ducked by kick)
    role: str = ""                # vocal | harmony | lead_solo | chords | rhythm | pad | bass | drums | perc | arp | custom
    active_sections: list[str] = field(default_factory=list)
    comp_amount: float = 0.35
    deesser_amount: float = 0.40
    reverb_predelay_ms: float = 24.0
    vocal_pocket_duck: float = 0.30

    def __post_init__(self) -> None:
        self.role = infer_track_role(self.name, self.role)

    def to_dict(self) -> dict[str, Any]:
        return {**vars(self), "active_sections": self.active_sections.copy()}

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "TrackMixSpec":
        t_name = str(data.get("name", "chords"))
        return cls(
            name=t_name,
            label=str(data.get("label", data.get("name", "Track"))),
            instrument=str(data.get("instrument", "electric_piano")),
            gain_db=float(data.get("gain_db", 0.0)),
            pan=float(data.get("pan", 0.0)),
            mute=bool(data.get("mute", False)),
            solo=bool(data.get("solo", False)),
            eq_low_db=float(data.get("eq_low_db", 0.0)),
            eq_mid_db=float(data.get("eq_mid_db", 0.0)),
            eq_high_db=float(data.get("eq_high_db", 0.0)),
            reverb_send=float(data.get("reverb_send", 0.20)),
            sidechain_duck=float(data.get("sidechain_duck", 0.22)),
            role=infer_track_role(t_name, str(data.get("role", ""))),
            comp_amount=bounded(data.get("comp_amount", .35)),
            deesser_amount=bounded(data.get("deesser_amount", .4)),
            reverb_predelay_ms=bounded(data.get("reverb_predelay_ms", 24), 250),
            vocal_pocket_duck=bounded(data.get("vocal_pocket_duck", .3)),
            active_sections=[str(x) for x in data.get("active_sections", []) if str(x).strip()],
        )


@dataclass
class SectionSpec:
    id: str
    kind: str                     # Intro | Verse | PreChorus | Chorus | Interlude | Bridge | Outro
    label: str
    bars: int = 4
    energy: float = 0.6           # 0.0 .. 1.0
    chords: list[dict[str, Any]] = field(default_factory=list)
    melody_notes: list[dict[str, Any]] = field(default_factory=list)
    bass_notes: list[dict[str, Any]] = field(default_factory=list)
    drum_grid: dict[str, list[int]] = field(default_factory=dict)
    arp_notes: list[dict[str, Any]] = field(default_factory=list)
    lyrics_lines: list[str] = field(default_factory=list)
    lyric_tokens: list[LyricToken] = field(default_factory=list)
    pattern_dsl: str = ""
    locked: bool = False
    key_offset_semitones: int = 0
    has_drum_fill: bool = True
    drum_fill_grid: dict[str, list[int]] = field(default_factory=dict)
    track_notes: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    comping_style: str = "auto"

    def to_dict(self, *, copy_notes: bool = True) -> dict[str, Any]:
        out = {k: v for k, v in vars(self).items() if k != "lyric_tokens"}
        if copy_notes:
            out = deepcopy(out)
        out["lyric_tokens"] = [t.to_dict() for t in self.lyric_tokens]
        return out

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, strict: bool = False) -> "SectionSpec":
        raw_chords = list(data.get("chords", []))
        chords = validate_section_chords(raw_chords) if strict else raw_chords
        raw_tn = data.get("track_notes") or {}
        clean_tn = {
            str(k): [dict(n) for n in v if isinstance(n, dict)]
            for k, v in raw_tn.items()
            if isinstance(v, list)
        } if isinstance(raw_tn, dict) else {}
        return cls(
            id=str(data.get("id", "verse_1")),
            kind=str(data.get("kind", "Verse")),
            label=str(data.get("label", data.get("kind", "Verse"))),
            bars=max(1, int(data.get("bars", 4))),
            energy=max(0.05, min(1.0, float(data.get("energy", 0.6)))),
            chords=chords,
            melody_notes=list(data.get("melody_notes", [])),
            bass_notes=list(data.get("bass_notes", [])),
            drum_grid=dict(data.get("drum_grid", {})),
            arp_notes=list(data.get("arp_notes", [])),
            lyrics_lines=list(data.get("lyrics_lines", [])),
            lyric_tokens=[LyricToken.from_dict(x) for x in data.get("lyric_tokens", [])],
            pattern_dsl=str(data.get("pattern_dsl", "")),
            locked=bool(data.get("locked", False)),
            key_offset_semitones=max(-6, min(6, int(data.get("key_offset_semitones", 0)))),
            has_drum_fill=bool(data.get("has_drum_fill", True)),
            drum_fill_grid=dict(data.get("drum_fill_grid", {})),
            track_notes=clean_tn,
            comping_style=choice(data.get("comping_style", "auto"), COMPING),
        )


@dataclass
class StyleDNA:
    id: str
    name: str
    source_type: str = "preset"   # preset | audio_extract | midi_extract | multi_track_persona
    bpm: int = 108
    swing_ratio: float = 0.04
    key_root: str = "F"
    scale_mode: str = "major"     # major | minor | dorian | pentatonic_major | pentatonic_minor
    chord_progression_degrees: list[str] = field(default_factory=list)
    harmonic_complexity: float = 0.72
    groove_density: float = 0.65
    spectral_warmth: float = 0.60
    spectral_air: float = 0.55
    energy_curve: list[float] = field(default_factory=lambda: [0.35, 0.55, 0.85, 0.45])
    pull_sheet_markdown: str = ""
    reference_melody_intervals: list[int] = field(default_factory=list)
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StyleDNA":
        return cls(
            id=str(data.get("id", "custom_dna")),
            name=str(data.get("name", "Custom Style DNA")),
            source_type=str(data.get("source_type", "preset")),
            bpm=int(data.get("bpm", 108)),
            swing_ratio=float(data.get("swing_ratio", 0.04)),
            key_root=str(data.get("key_root", "F")),
            scale_mode=str(data.get("scale_mode", "major")),
            chord_progression_degrees=list(data.get("chord_progression_degrees", [])),
            harmonic_complexity=float(data.get("harmonic_complexity", 0.72)),
            groove_density=float(data.get("groove_density", 0.65)),
            spectral_warmth=float(data.get("spectral_warmth", 0.60)),
            spectral_air=float(data.get("spectral_air", 0.55)),
            energy_curve=[float(x) for x in data.get("energy_curve", [0.35, 0.55, 0.85, 0.45])],
            pull_sheet_markdown=str(data.get("pull_sheet_markdown", "")),
            reference_melody_intervals=[int(x) for x in data.get("reference_melody_intervals", [])],
            tags=[str(x) for x in data.get("tags", [])],
        )


TIME_SIGNATURES = ("4/4", "3/4", "6/8")


def quarter_beats_per_bar(time_sig: str) -> int:
    """The beat, duration and BPM fields always use MIDI quarter notes."""
    if time_sig not in TIME_SIGNATURES:
        raise ValueError(f"Unsupported time signature: {time_sig}")
    return 4 if time_sig == "4/4" else 3


def strong_beats(time_sig: str) -> tuple[float, ...]:
    return {"4/4": (0.0, 2.0), "3/4": (0.0,), "6/8": (0.0, 1.5)}[time_sig]


@dataclass
class WishBlueprint:
    title: str
    wish_text: str
    genre_pack_id: str = "citypop_1984"
    language_mode: str = "zh"     # zh | ja | en | zh_en | ja_en
    vocal_gender: str = "female"  # female | male | instrumental
    key_root: str = "F"
    scale_mode: str = "major"
    bpm: int = 108
    time_sig: str = "4/4"
    mood_x: float = 0.62          # 0.0 (dark/deep) .. 1.0 (bright/shimmering)
    mood_y: float = 0.58          # 0.0 (calm/intimate) .. 1.0 (energetic/driving)
    game_loop_mode: bool = False  # Seamless zero-crossing loop + Calm/Tension/Combat stems
    ambience_texture: str = "vinyl_breeze"  # none | vinyl_breeze | night_rain | ocean_wave
    style_dna_id: str = ""
    form_preset: str = "standard_3m15s"     # sketch_45s | standard_3m15s | epic_5m30s | game_loop_64b | custom
    cover_strength: float = 0.68            # 0.0 .. 1.0 white-box guide strength for Core 2 ACE-Step Cover
    sections: list[SectionSpec] = field(default_factory=list)
    tracks_mix: list[TrackMixSpec] = field(default_factory=list)
    prompt_tags_export: str = ""  # Ready-to-use prompt tags for ACE-Step 1.5 / CosyVoice 2 / Lyria
    provenance: dict[str, Any] = field(default_factory=dict)

    master_preset: str = "studio_warm"
    automation_lanes: dict[str, dict[str, list[dict[str, float]]]] = field(default_factory=dict)
    lora_id: str = ""
    lora_strength: float = .65

    def __post_init__(self):
        from .lora import validate_name
        if self.automation_lanes or not isinstance(self.automation_lanes, dict):
            validate_lanes(self.automation_lanes)
        if self.lora_id != "":
            validate_name(self.lora_id)
        if type(self.lora_strength) not in (int,float) or not 0 <= self.lora_strength <= 1:
            raise ValueError("Invalid LoRA strength")

    def total_bars(self) -> int:
        return sum(s.bars for s in self.sections)

    def beats_per_bar(self) -> int:
        return quarter_beats_per_bar(self.time_sig)

    def duration_seconds(self) -> float:
        total_beats = self.total_bars() * self.beats_per_bar()
        return round(total_beats * 60.0 / max(40, self.bpm), 2)

    def to_dict(self, *, copy_notes: bool = True) -> dict[str, Any]:
        return {
            "title": self.title,
            "wish_text": self.wish_text,
            "genre_pack_id": self.genre_pack_id,
            "language_mode": self.language_mode,
            "vocal_gender": self.vocal_gender,
            "key_root": self.key_root,
            "scale_mode": self.scale_mode,
            "bpm": self.bpm,
            "time_sig": self.time_sig,
            "mood_x": self.mood_x,
            "mood_y": self.mood_y,
            "game_loop_mode": self.game_loop_mode,
            "ambience_texture": self.ambience_texture,
            "style_dna_id": self.style_dna_id,
            "form_preset": self.form_preset,
            "cover_strength": round(max(0.0, min(1.0, float(self.cover_strength))), 2),
            "master_preset": self.master_preset,
            "automation_lanes": deepcopy(self.automation_lanes),
            "lora_id": self.lora_id, "lora_strength": self.lora_strength,
            "total_bars": self.total_bars(),
            "duration_seconds": self.duration_seconds(),
            "sections": [s.to_dict(copy_notes=copy_notes) for s in self.sections],
            "tracks_mix": [t.to_dict() for t in self.tracks_mix],
            "prompt_tags_export": self.prompt_tags_export,
            "provenance": self.provenance,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, strict: bool = False) -> "WishBlueprint":
        quarter_beats_per_bar(str(data.get("time_sig", "4/4")))
        return cls(
            title=str(data.get("title", "未命名音愿")),
            wish_text=str(data.get("wish_text", "")),
            automation_lanes=deepcopy(data.get("automation_lanes",{})),
            lora_id=data.get("lora_id",""), lora_strength=data.get("lora_strength",.65),
            master_preset=choice(data.get("master_preset", "studio_warm"), MASTER_PRESETS),
            genre_pack_id=str(data.get("genre_pack_id", "citypop_1984")),
            language_mode=str(data.get("language_mode", "zh")),
            vocal_gender=str(data.get("vocal_gender", "female")),
            key_root=str(data.get("key_root", "F")),
            scale_mode=str(data.get("scale_mode", "major")),
            bpm=max(48, min(220, int(data.get("bpm", 108)))),
            time_sig=str(data.get("time_sig", "4/4")),
            mood_x=float(data.get("mood_x", 0.62)),
            mood_y=float(data.get("mood_y", 0.58)),
            game_loop_mode=bool(data.get("game_loop_mode", False)),
            ambience_texture=str(data.get("ambience_texture", "vinyl_breeze")),
            style_dna_id=str(data.get("style_dna_id", "")),
            form_preset=str(data.get("form_preset", "standard_3m15s")),
            cover_strength=max(0.0, min(1.0, float(data.get("cover_strength", 0.68)))),
            sections=[SectionSpec.from_dict(x, strict=strict) for x in data.get("sections", [])],
            tracks_mix=[TrackMixSpec.from_dict(x) for x in data.get("tracks_mix", [])],
            prompt_tags_export=str(data.get("prompt_tags_export", "")),
            provenance=dict(data.get("provenance", {})),
        )


@dataclass
class QAReport:
    passed: bool
    overall_score: float
    blueprint_hash: str
    gates: dict[str, dict[str, Any]] = field(default_factory=dict)
    warnings: list[str] = field(default_factory=list)
    checked_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "QAReport":
        return cls(
            passed=bool(data.get("passed", False)),
            overall_score=float(data.get("overall_score", 0.0)),
            blueprint_hash=str(data.get("blueprint_hash", "")),
            gates=dict(data.get("gates", {})),
            warnings=list(data.get("warnings", [])),
            checked_at=str(data.get("checked_at", utc_now_iso())),
        )


@dataclass
class SongProject:
    project_id: str
    blueprint: WishBlueprint
    created_at: str = field(default_factory=utc_now_iso)
    updated_at: str = field(default_factory=utc_now_iso)
    revision: int = 1
    active_variant: str = "A"
    engine_mode: str = "symbolic_whitebox"
    variants: dict[str, dict[str, Any]] = field(default_factory=dict)
    artifacts: dict[str, str] = field(default_factory=dict)
    render_manifests: dict[str, Any] = field(default_factory=dict)
    qa_report: dict[str, Any] = field(default_factory=dict)
    retry_count: int = 0
    repair_state: dict[str, Any] = field(default_factory=dict)
    instance_id: str = ""
    last_commit_tx: dict[str, Any] = field(default_factory=dict)

    def to_dict(self, *, copy_notes: bool = True) -> dict[str, Any]:
        """Borrow score collections only for immediate read-only serialization."""
        return {
            "project_id": self.project_id,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "revision": int(self.revision),
            "active_variant": self.active_variant,
            "engine_mode": self.engine_mode,
            "blueprint": self.blueprint.to_dict(copy_notes=copy_notes),
            "variants": self.variants,
            "artifacts": self.artifacts,
            "render_manifests": self.render_manifests,
            "qa_report": self.qa_report,
            "retry_count": self.retry_count,
            "repair_state": self.repair_state,
            "instance_id": self.instance_id,
            "last_commit_tx": self.last_commit_tx,
        }

    @classmethod
    def from_dict(cls, data: dict[str, Any], *, strict: bool = False) -> "SongProject":
        raw_rev = data.get("revision", 1)
        try:
            rev = max(1, int(raw_rev))
        except (TypeError, ValueError):
            rev = 1
        return cls(
            project_id=str(data["project_id"]),
            blueprint=WishBlueprint.from_dict(data.get("blueprint", {}), strict=strict),
            created_at=str(data.get("created_at", utc_now_iso())),
            updated_at=str(data.get("updated_at", utc_now_iso())),
            revision=rev,
            active_variant=str(data.get("active_variant", "A")),
            engine_mode=str(data.get("engine_mode", "symbolic_whitebox")),
            variants=dict(data.get("variants", {})),
            artifacts=dict(data.get("artifacts", {})),
            render_manifests=dict(data.get("render_manifests", {})),
            qa_report=dict(data.get("qa_report", {})),
            retry_count=int(data.get("retry_count", 0)),
            repair_state=dict(data.get("repair_state", {})),
            instance_id=str(data.get("instance_id") or ""),
            last_commit_tx=dict(data.get("last_commit_tx") or {}),
        )
