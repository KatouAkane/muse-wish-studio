"""Multi-Format Deliverable Export Suite (A4 Printable Lead Sheet, Rotating Vinyl Card & Stem ZIP).

100% Offline Self-Contained & MIT Clean-Room:
1. `lead_sheet.html`: A4 print-ready numbered Jianpu (`MusePattern`) + chord grid + trilingual phonetic
   alignment + monochrome/color-compatible engraving CSS.
2. `lyric_card.html`: Obsidian-Aurora interactive rotating 33⅓ RPM vinyl lyric card synced to `<audio>`
   or standalone beat-clock timer, with zero external CDN dependencies.
3. `export_project_bundle`: Packages `master.wav`, 5 `stems/*.wav` (plus `game_layers/*.wav`),
   `song.mid`, `lead_sheet.html`, `lyric_card.html`, `prompt_tags.txt`, `blueprint.json`,
   and `qa_report.json` into a verified `.zip` release bundle.
"""

from __future__ import annotations

import hashlib
import html
import io
import json
import os
import re
import uuid
import zipfile
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import soundfile as sf

from ..audio.engine_router import AudioEngineRouter
from ..audio.offline_synth import DEFAULT_SAMPLE_RATE
from ..audio_qa_gate import compute_blueprint_hash, run_audio_qa_gate
from ..models import QAReport, SectionSpec, WishBlueprint, utc_now_iso
from ..safe_fs import (
    assert_safe_descendant,
    assert_safe_root_dir,
    directory_session,
    replace_session_entry,
    is_reparse_or_symlink,
    safe_copy_file_verified,
    safe_mkdir_within,
    safe_read_bytes,
    safe_read_text,
    safe_write_text_atomic,
    safe_write_via_callback_atomic,
)
from ..wish_composer import notes_to_musepattern
from .midi_writer import build_blueprint_midi_bytes

REQUIRED_STEM_NAMES: tuple[str, ...] = ("vocal", "chords", "bass", "drums", "arp")
REQUIRED_GAME_LAYER_NAMES: tuple[str, ...] = ("calm", "tension", "combat")
_SAFE_TRACK_NAME_RE = re.compile(r"^[a-zA-Z0-9_-]{1,40}$")


class QAEvaluationError(RuntimeError):
    """Raised when deterministic 4-Gate QA fails with an unexpected I/O or runtime exception."""


def _inspect_wav_digest(root_dir: Path, rel_path: str) -> dict[str, Any]:
    """Reads WAV header metadata and SHA-256 digest through a single verified handle."""
    raw = safe_read_bytes(root_dir, rel_path)
    if len(raw) < 44 or raw[:4] != b"RIFF" or raw[8:12] != b"WAVE":
        raise ValueError(f"Invalid WAV container at '{rel_path}'.")
    info = sf.info(io.BytesIO(raw))
    sha = hashlib.sha256(raw).hexdigest()
    return {
        "sha256": sha,
        "bytes": len(raw),
        "sample_rate": int(info.samplerate),
        "frames": int(info.frames),
        "channels": int(info.channels),
        "duration_sec": round(float(info.frames) / max(1, int(info.samplerate)), 4),
    }


def build_render_credential(
    blueprint: WishBlueprint,
    audio_dir: str | Path,
    *,
    engine_mode: str = "symbolic_whitebox",
    requested_engine: str | None = None,
    sample_rate: int | None = None,
    scope: str = "audio",
    generation_id: str = "",
    active_variant: str = "A",
) -> dict[str, Any]:
    """Builds a verifiable render credential binding blueprint, engine, sample rate, and WAV SHA-256 digests."""
    root = assert_safe_root_dir(audio_dir, allow_missing=False)
    master_wav = assert_safe_descendant(root, root / "master.wav", allow_equal=False)
    if not master_wav.is_file():
        raise FileNotFoundError(f"Cannot build render credential: '{master_wav}' does not exist.")
    master_meta = _inspect_wav_digest(root, "master.wav")
    actual_sr = int(master_meta["sample_rate"])
    if sample_rate is not None and actual_sr != int(sample_rate) and engine_mode == "symbolic_whitebox":
        raise ValueError(f"Rendered master sample rate {actual_sr} Hz does not match requested {sample_rate} Hz.")

    stems_meta: dict[str, dict[str, Any]] = {}
    stems_dir = root / "stems"
    if stems_dir.exists() and not is_reparse_or_symlink(stems_dir) and stems_dir.is_dir():
        assert_safe_descendant(root, stems_dir, allow_equal=False)
        for stem_name in REQUIRED_STEM_NAMES:
            rel_stem = f"stems/{stem_name}.wav"
            stem_fp = root / "stems" / f"{stem_name}.wav"
            if stem_fp.exists() and not is_reparse_or_symlink(stem_fp) and stem_fp.is_file():
                stems_meta[stem_name] = {
                    "rel": rel_stem,
                    **_inspect_wav_digest(root, rel_stem),
                }

    layers_meta: dict[str, dict[str, Any]] = {}
    layers_dir = root / "game_layers"
    if layers_dir.exists() and not is_reparse_or_symlink(layers_dir) and layers_dir.is_dir():
        assert_safe_descendant(root, layers_dir, allow_equal=False)
        for layer_name in REQUIRED_GAME_LAYER_NAMES:
            rel_layer = f"game_layers/{layer_name}.wav"
            layer_fp = root / "game_layers" / f"{layer_name}.wav"
            if layer_fp.exists() and not is_reparse_or_symlink(layer_fp) and layer_fp.is_file():
                layers_meta[layer_name] = {
                    "rel": rel_layer,
                    **_inspect_wav_digest(root, rel_layer),
                }

    credential = {
        "schema_version": 2,
        "scope": scope,
        "generation_id": str(generation_id or ""),
        "active_variant": str(active_variant or "A"),
        "blueprint_hash": compute_blueprint_hash(blueprint),
        "engine_mode": str(engine_mode),
        "requested_engine": str(requested_engine or engine_mode),
        "sample_rate": actual_sr,
        "requested_sample_rate": int(sample_rate) if sample_rate is not None else actual_sr,
        "game_loop_mode": bool(blueprint.game_loop_mode),
        "master": {"rel": "master.wav", **master_meta},
        "stems": stems_meta,
        "game_layers": layers_meta,
        "rendered_at": utc_now_iso(),
    }
    safe_write_text_atomic(root, "render_manifest.json", json.dumps(credential, ensure_ascii=False, indent=2))
    return credential


def verify_render_credential_detailed(
    audio_dir: str | Path,
    *,
    expected_blueprint_hash: str,
    expected_sample_rate: int,
    expected_engine_mode: str | None = None,
    credential: dict[str, Any] | None = None,
    require_game_layers: bool = False,
) -> tuple[bool, str, dict[str, Any] | None]:
    """Verifies master, canonical 5-stem set, optional game layers, blueprint hash, engine, and SHA-256."""
    try:
        root = assert_safe_root_dir(audio_dir, allow_missing=False)
    except Exception:
        return False, "audio_dir_missing_or_unsafe", None

    cred = credential
    if cred is None:
        try:
            cred = json.loads(safe_read_text(root, "render_manifest.json", max_bytes=2 * 1024 * 1024))
        except FileNotFoundError:
            return False, "render_manifest_missing", None
        except Exception:
            return False, "render_manifest_corrupt", None

    if not isinstance(cred, dict):
        return False, "render_manifest_invalid", None
    if cred.get("blueprint_hash") != expected_blueprint_hash:
        return False, "blueprint_hash_mismatch", None
    if int(cred.get("sample_rate", -1)) != int(expected_sample_rate):
        return False, "sample_rate_mismatch", None
    if expected_engine_mode is not None:
        c_eng = str(cred.get("engine_mode", ""))
        c_req = str(cred.get("requested_engine", c_eng))
        if expected_engine_mode != c_eng and expected_engine_mode != c_req:
            return False, "engine_mode_mismatch", None

    master_rec = cred.get("master") or {}
    master_rel = str(master_rec.get("rel", "master.wav"))
    if master_rel != "master.wav":
        return False, "master_rel_invalid", None
    try:
        actual_master = _inspect_wav_digest(root, master_rel)
    except FileNotFoundError:
        return False, "master_wav_missing", None
    except Exception:
        return False, "master_wav_unreadable", None

    if actual_master["sha256"] != master_rec.get("sha256"):
        return False, "master_sha256_mismatch", None
    if actual_master["sample_rate"] != int(expected_sample_rate):
        return False, "master_actual_sample_rate_mismatch", None
    if actual_master["frames"] != int(master_rec.get("frames", -1)):
        return False, "master_frames_mismatch", None

    stems_map = cred.get("stems") or {}
    if not isinstance(stems_map, dict) or not stems_map:
        return False, "stems_missing_in_credential", None
    missing_req = [s for s in REQUIRED_STEM_NAMES if s not in stems_map]
    if missing_req:
        return False, f"required_stems_missing:{','.join(missing_req)}", None
    for stem_name, stem_rec in stems_map.items():
        if not _SAFE_TRACK_NAME_RE.match(str(stem_name)):
            return False, f"stem_name_invalid:{stem_name}", None
        expected_rel = f"stems/{stem_name}.wav"
        srel = str((stem_rec or {}).get("rel", expected_rel))
        if srel != expected_rel:
            return False, f"stem_rel_invalid:{stem_name}", None
        try:
            actual_s = _inspect_wav_digest(root, srel)
        except FileNotFoundError:
            return False, f"stem_missing:{stem_name}", None
        except Exception:
            return False, f"stem_unreadable:{stem_name}", None
        if actual_s["sha256"] != stem_rec.get("sha256"):
            return False, f"stem_sha256_mismatch:{stem_name}", None
        if actual_s["sample_rate"] != int(expected_sample_rate):
            return False, f"stem_sample_rate_mismatch:{stem_name}", None

    if require_game_layers:
        layers_map = cred.get("game_layers") or {}
        if not isinstance(layers_map, dict) or not layers_map:
            return False, "game_layers_missing", None
        missing_layers = [l for l in REQUIRED_GAME_LAYER_NAMES if l not in layers_map]
        if missing_layers:
            return False, f"required_game_layers_missing:{','.join(missing_layers)}", None
        for lname, lrec in layers_map.items():
            if not _SAFE_TRACK_NAME_RE.match(str(lname)):
                return False, f"game_layer_name_invalid:{lname}", None
            expected_lrel = f"game_layers/{lname}.wav"
            lrel = str((lrec or {}).get("rel", expected_lrel))
            if lrel != expected_lrel:
                return False, f"game_layer_rel_invalid:{lname}", None
            try:
                actual_l = _inspect_wav_digest(root, lrel)
            except FileNotFoundError:
                return False, f"game_layer_missing:{lname}", None
            except Exception:
                return False, f"game_layer_unreadable:{lname}", None
            if actual_l["sha256"] != lrec.get("sha256"):
                return False, f"game_layer_sha256_mismatch:{lname}", None

    return True, "verified", cred


def verify_render_credential(
    audio_dir: str | Path,
    *,
    expected_blueprint_hash: str,
    expected_sample_rate: int,
    expected_engine_mode: str | None = None,
    credential: dict[str, Any] | None = None,
    require_game_layers: bool = False,
) -> tuple[bool, str]:
    """Verifies that an audio directory's master & stems match exact blueprint, engine, sample rate, and SHA-256."""
    ok, reason, _ = verify_render_credential_detailed(
        audio_dir,
        expected_blueprint_hash=expected_blueprint_hash,
        expected_sample_rate=expected_sample_rate,
        expected_engine_mode=expected_engine_mode,
        credential=credential,
        require_game_layers=require_game_layers,
    )
    return ok, reason


def _slugify(title: str) -> str:
    cleaned = re.sub(r"[^\w\u4e00-\u9fff\u3040-\u30ff-]+", "_", title.strip())
    return cleaned.strip("_")[:32] or "musewish_project"


def _section_bar_jianpu_cells(sec: SectionSpec, key_root: str, scale_mode: str) -> list[dict[str, str]]:
    """Splits a section into per-bar `{chord, jianpu, lyric}` cells for A4 Lead Sheet engraving."""
    dsl = sec.pattern_dsl or notes_to_musepattern(sec.melody_notes, key_root=key_root, scale_mode=scale_mode, bars=sec.bars)
    bar_strs = [b.strip() for b in dsl.split("|")]
    while len(bar_strs) < sec.bars:
        bar_strs.append("0 - - -")

    beats_per_bar = 4.0
    cells: list[dict[str, str]] = []
    for b in range(sec.bars):
        chord_sym = sec.chords[b % len(sec.chords)]["symbol"] if sec.chords else key_root
        toks_in_bar = [
            t for t in sec.lyric_tokens if (b * beats_per_bar - 0.05) <= t.beat_start < ((b + 1) * beats_per_bar - 0.05)
        ]
        if toks_in_bar:
            sep = " " if any(t.lang == "en" for t in toks_in_bar) else ""
            lyric_str = sep.join(t.text for t in toks_in_bar)
            phon_str = " ".join(t.phonetic for t in toks_in_bar if t.phonetic)
        else:
            lyric_str = "（器乐呼吸）" if sec.lyrics_lines else "—"
            phon_str = ""
        cells.append(
            {
                "bar_num": str(b + 1),
                "chord": chord_sym,
                "jianpu": bar_strs[b],
                "lyric": lyric_str,
                "phonetic": phon_str,
            }
        )
    return cells


def render_lead_sheet_html(
    blueprint: WishBlueprint,
    qa_report: QAReport | dict[str, Any] | None = None,
) -> str:
    """Generates a self-contained A4 printable numbered-Jianpu + Chord Lead Sheet HTML document."""
    qa_dict = qa_report.to_dict() if isinstance(qa_report, QAReport) else (qa_report or {})
    qa_score = qa_dict.get("overall_score", "—")
    qa_badge = f"QA Gate PASS · {qa_score}" if qa_dict.get("passed", True) else f"QA Gate CHECK · {qa_score}"

    sections_html: list[str] = []
    bar_counter = 1
    for sec in blueprint.sections:
        cells = _section_bar_jianpu_cells(sec, blueprint.key_root, blueprint.scale_mode)
        cell_boxes: list[str] = []
        for c in cells:
            phon_line = f'<div class="bar-phon">{html.escape(c["phonetic"])}</div>' if c["phonetic"] else ""
            cell_boxes.append(
                f'<div class="bar-cell">'
                f'<div class="bar-top"><span class="chord-sym">{html.escape(c["chord"])}</span>'
                f'<span class="bar-idx">#{bar_counter}</span></div>'
                f'<div class="bar-jianpu">{html.escape(c["jianpu"])}</div>'
                f'<div class="bar-lyric">{html.escape(c["lyric"])}</div>'
                f"{phon_line}"
                f"</div>"
            )
            bar_counter += 1

        sections_html.append(
            f'<section class="score-section">'
            f'<div class="sec-header">'
            f'<strong>[{html.escape(sec.kind)}] {html.escape(sec.label)}</strong>'
            f'<span>{sec.bars} Bars · Energy {int(sec.energy * 100)}%</span>'
            f"</div>"
            f'<div class="bar-grid">{"".join(cell_boxes)}</div>'
            f"</section>"
        )

    unique_chords: dict[str, list[int]] = {}
    for sec in blueprint.sections:
        for ch in sec.chords:
            sym = str(ch.get("symbol", "C"))
            if sym not in unique_chords:
                unique_chords[sym] = list(ch.get("midi_voicing", []))

    voicing_chips = "".join(
        f'<span class="voicing-chip"><b>{html.escape(sym)}</b> MIDI {voicing}</span>'
        for sym, voicing in unique_chords.items()
    )

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{html.escape(blueprint.title)} — A4 简谱与和弦总谱 (MuseWish Lead Sheet)</title>
<style>
  @page {{ size: A4 portrait; margin: 14mm; }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    padding: 24px;
    background: #f4f5f7;
    color: #151821;
    font-family: "Songti SC", "Noto Serif CJK SC", "SimSun", Georgia, serif;
  }}
  .sheet-page {{
    max-width: 210mm;
    margin: 0 auto;
    background: #ffffff;
    padding: 16mm;
    border: 1px solid #d5d9e2;
    box-shadow: 0 10px 30px rgba(15, 23, 42, 0.08);
  }}
  .sheet-header {{
    border-bottom: 2px solid #151821;
    padding-bottom: 12px;
    margin-bottom: 18px;
    display: flex;
    justify-content: space-between;
    align-items: flex-end;
    gap: 16px;
  }}
  h1 {{
    margin: 0 0 6px 0;
    font-family: "PingFang SC", "Microsoft YaHei", sans-serif;
    font-size: 24px;
    letter-spacing: 0.5px;
  }}
  .wish-sub {{ font-size: 12.5px; color: #4b5563; margin: 0; }}
  .meta-specs {{
    text-align: right;
    font-family: "Consolas", "Courier New", monospace;
    font-size: 12.5px;
    line-height: 1.55;
  }}
  .qa-pill {{
    display: inline-block;
    border: 1px solid #151821;
    padding: 1px 8px;
    font-weight: 700;
    font-size: 11px;
    margin-top: 4px;
  }}
  .score-section {{ margin-bottom: 18px; break-inside: avoid; }}
  .sec-header {{
    display: flex;
    justify-content: space-between;
    font-family: "PingFang SC", "Microsoft YaHei", sans-serif;
    font-size: 13px;
    background: #eef1f6;
    border-left: 4px solid #151821;
    padding: 5px 10px;
    margin-bottom: 8px;
  }}
  .bar-grid {{
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    border-top: 1.5px solid #151821;
    border-left: 1.5px solid #151821;
  }}
  .bar-cell {{
    border-right: 1.5px solid #151821;
    border-bottom: 1.5px solid #151821;
    padding: 7px 8px;
    min-height: 76px;
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }}
  .bar-top {{ display: flex; justify-content: space-between; align-items: baseline; }}
  .chord-sym {{
    font-family: "Arial", sans-serif;
    font-weight: 700;
    font-size: 13px;
    text-decoration: underline;
    text-underline-offset: 2px;
  }}
  .bar-idx {{ font-size: 10px; color: #6b7280; font-family: monospace; }}
  .bar-jianpu {{
    font-family: "Consolas", "Courier New", monospace;
    font-size: 14.5px;
    font-weight: 700;
    margin: 6px 0 4px 0;
    letter-spacing: 0.4px;
  }}
  .bar-lyric {{ font-size: 12.5px; line-height: 1.35; font-weight: 600; }}
  .bar-phon {{ font-size: 10px; color: #525866; font-family: monospace; margin-top: 2px; }}
  .voicing-box {{
    margin-top: 16px;
    padding-top: 10px;
    border-top: 1px dashed #9ca3af;
    font-size: 11.5px;
  }}
  .voicing-chip {{
    display: inline-block;
    border: 1px solid #cbd5e1;
    padding: 2px 7px;
    margin: 3px 6px 3px 0;
    font-family: monospace;
  }}
  .sheet-footer {{
    margin-top: 14px;
    font-size: 11px;
    color: #4b5563;
    display: flex;
    justify-content: space-between;
    gap: 12px;
  }}
  @media print {{
    body {{ background: #ffffff; padding: 0; }}
    .sheet-page {{ border: none; box-shadow: none; padding: 0; max-width: none; }}
  }}
</style>
</head>
<body>
  <main class="sheet-page">
    <header class="sheet-header">
      <div>
        <h1>{html.escape(blueprint.title)}</h1>
        <p class="wish-sub">许愿母题：{html.escape(blueprint.wish_text)}</p>
      </div>
      <div class="meta-specs">
        <div>1 = <strong>{html.escape(blueprint.key_root)}</strong> ({html.escape(blueprint.scale_mode)}) · {html.escape(blueprint.time_sig)}</div>
        <div>♩ = <strong>{blueprint.bpm} BPM</strong> · {blueprint.total_bars()} Bars ({blueprint.duration_seconds()}s)</div>
        <div class="qa-pill">{html.escape(qa_badge)}</div>
      </div>
    </header>
    {"".join(sections_html)}
    <section class="voicing-box">
      <div><strong>平滑声部连接指法参考 (Keyboard Voicings)</strong>：{voicing_chips}</div>
      <div style="margin-top:6px;"><strong>Phase 2 声学引擎标签 (Prompt Tags)</strong>：<code>{html.escape(blueprint.prompt_tags_export)}</code></div>
    </section>
    <footer class="sheet-footer">
      <span>Generated by MuseWish Studio (100% MIT Clean-Room White-Box Score)</span>
      <span>Pack: {html.escape(blueprint.genre_pack_id)} · Lang: {html.escape(blueprint.language_mode)}</span>
    </footer>
  </main>
</body>
</html>
"""


def render_vinyl_lyric_card_html(
    blueprint: WishBlueprint,
    audio_filename: str = "master.wav",
    qa_report: QAReport | dict[str, Any] | None = None,
) -> str:
    """Generates an Obsidian-Aurora rotating vinyl interactive lyric card (`lyric_card.html`)."""
    qa_dict = qa_report.to_dict() if isinstance(qa_report, QAReport) else (qa_report or {})
    sec_per_beat = 60.0 / max(48, blueprint.bpm)
    beats_per_bar = int(blueprint.time_sig.split("/")[0]) if "/" in blueprint.time_sig else 4

    timed_lines: list[dict[str, Any]] = []
    beat_cursor = 0.0
    for sec in blueprint.sections:
        sec_beats = float(sec.bars * beats_per_bar)
        if sec.lyrics_lines:
            step_beats = sec_beats / max(1, len(sec.lyrics_lines))
            for idx, ln in enumerate(sec.lyrics_lines):
                t_start = round((beat_cursor + idx * step_beats) * sec_per_beat, 2)
                timed_lines.append(
                    {
                        "time": t_start,
                        "section": sec.label,
                        "text": ln,
                    }
                )
        else:
            timed_lines.append(
                {
                    "time": round(beat_cursor * sec_per_beat, 2),
                    "section": sec.label,
                    "text": f"♪ [{sec.label} · {sec.bars} 小节器乐律动]",
                }
            )
        beat_cursor += sec_beats

    lyric_rows_html = "".join(
        f'<div class="lyric-line" data-time="{item["time"]}" onclick="seekLine({item["time"]}, this)">'
        f'<span class="l-time">{int(item["time"] // 60):02d}:{item["time"] % 60:04.1f}</span>'
        f'<span class="l-text">{html.escape(item["text"])}</span>'
        f"</div>"
        for item in timed_lines
    )

    qa_score_txt = f"{qa_dict.get('overall_score', 100.0)} pts"

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{html.escape(blueprint.title)} — 黑胶动态歌词卡 (MuseWish Vinyl Card)</title>
<style>
  :root {{
    --bg-deep: #090b12;
    --panel: rgba(18, 23, 38, 0.86);
    --aurora-1: #38bdf8;
    --aurora-2: #a855f7;
    --aurora-3: #2dd4bf;
    --text-main: #f1f5f9;
    --text-dim: #94a3b8;
  }}
  * {{ box-sizing: border-box; }}
  body {{
    margin: 0;
    min-height: 100vh;
    background:
      radial-gradient(circle at 18% 20%, rgba(56, 189, 248, 0.16), transparent 42%),
      radial-gradient(circle at 82% 78%, rgba(168, 85, 247, 0.18), transparent 45%),
      var(--bg-deep);
    color: var(--text-main);
    font-family: "PingFang SC", "Hiragino Sans", "Microsoft YaHei", system-ui, sans-serif;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 24px;
  }}
  .card-shell {{
    width: min(960px, 100%);
    background: var(--panel);
    border: 1px solid rgba(148, 163, 184, 0.18);
    border-radius: 24px;
    padding: 32px;
    display: grid;
    grid-template-columns: 320px 1fr;
    gap: 32px;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.55);
  }}
  @media (max-width: 760px) {{
    .card-shell {{ grid-template-columns: 1fr; padding: 22px; }}
  }}
  .vinyl-stage {{
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 18px;
  }}
  .vinyl-disc {{
    width: 248px;
    height: 248px;
    border-radius: 50%;
    background:
      repeating-radial-gradient(circle at center, #11141d 0px, #11141d 3px, #1d2333 4px, #11141d 6px);
    box-shadow: 0 14px 36px rgba(0, 0, 0, 0.65), inset 0 0 24px rgba(56, 189, 248, 0.18);
    display: flex;
    align-items: center;
    justify-content: center;
    position: relative;
    animation: spinDisc 8s linear infinite;
    animation-play-state: paused;
  }}
  .vinyl-disc.spinning {{ animation-play-state: running; }}
  @keyframes spinDisc {{
    from {{ transform: rotate(0deg); }}
    to {{ transform: rotate(360deg); }}
  }}
  .vinyl-label {{
    width: 92px;
    height: 92px;
    border-radius: 50%;
    background: linear-gradient(135deg, var(--aurora-1), var(--aurora-2));
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    text-align: center;
    padding: 8px;
    color: #090b12;
    font-weight: 800;
    font-size: 11px;
    box-shadow: 0 0 0 6px #0c0f18;
  }}
  .spindle-hole {{
    width: 12px;
    height: 12px;
    border-radius: 50%;
    background: #090b12;
    margin-bottom: 4px;
  }}
  .spin-btn {{
    background: linear-gradient(135deg, var(--aurora-1), var(--aurora-3));
    color: #06101a;
    border: none;
    border-radius: 999px;
    padding: 9px 22px;
    font-weight: 700;
    cursor: pointer;
    font-size: 13px;
  }}
  audio {{ width: 100%; height: 36px; }}
  .meta-badges {{ display: flex; flex-wrap: wrap; gap: 8px; margin: 10px 0 16px 0; }}
  .badge {{
    font-size: 11.5px;
    padding: 3px 10px;
    border-radius: 999px;
    background: rgba(56, 189, 248, 0.12);
    border: 1px solid rgba(56, 189, 248, 0.30);
    color: #bae6fd;
  }}
  h1 {{ margin: 0; font-size: 24px; letter-spacing: 0.4px; }}
  .wish-quote {{ margin: 6px 0 0 0; font-size: 13px; color: var(--text-dim); }}
  .lyrics-scroll {{
    max-height: 310px;
    overflow-y: auto;
    padding-right: 8px;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }}
  .lyric-line {{
    padding: 8px 12px;
    border-radius: 10px;
    cursor: pointer;
    transition: all 0.2s ease;
    color: var(--text-dim);
    display: flex;
    gap: 12px;
    align-items: baseline;
  }}
  .lyric-line:hover, .lyric-line.active {{
    background: rgba(45, 212, 191, 0.13);
    color: #ffffff;
    transform: translateX(4px);
  }}
  .l-time {{ font-family: monospace; font-size: 11.5px; opacity: 0.72; min-width: 44px; }}
  .l-text {{ font-size: 15px; font-weight: 500; }}
</style>
</head>
<body>
  <div class="card-shell">
    <div class="vinyl-stage">
      <div class="vinyl-disc" id="vinylDisc">
        <div class="vinyl-label">
          <div class="spindle-hole"></div>
          <span>{html.escape(blueprint.key_root)} {blueprint.bpm}</span>
          <span style="font-size:9px;opacity:0.8;">MUSEWISH</span>
        </div>
      </div>
      <button class="spin-btn" id="toggleBtn" onclick="toggleSpin()">▶ 播放 / 旋转黑胶</button>
      <audio id="player" controls preload="metadata" src="{html.escape(audio_filename)}"></audio>
    </div>
    <div>
      <h1>{html.escape(blueprint.title)}</h1>
      <p class="wish-quote">“{html.escape(blueprint.wish_text)}”</p>
      <div class="meta-badges">
        <span class="badge">{blueprint.bpm} BPM · {html.escape(blueprint.time_sig)}</span>
        <span class="badge">Key: {html.escape(blueprint.key_root)} {html.escape(blueprint.scale_mode)}</span>
        <span class="badge">Lang: {html.escape(blueprint.language_mode)}</span>
        <span class="badge">QA: {html.escape(qa_score_txt)}</span>
      </div>
      <div class="lyrics-scroll" id="lyricsBox">
        {lyric_rows_html}
      </div>
    </div>
  </div>
  <script>
    const disc = document.getElementById('vinylDisc');
    const player = document.getElementById('player');
    const lines = Array.from(document.querySelectorAll('.lyric-line'));
    let demoTimer = null;
    let demoSec = 0;

    function highlightAt(sec) {{
      let activeIdx = 0;
      for (let i = 0; i < lines.length; i++) {{
        if (sec >= parseFloat(lines[i].dataset.time || '0')) activeIdx = i;
      }}
      lines.forEach((el, idx) => el.classList.toggle('active', idx === activeIdx));
    }}

    player.addEventListener('play', () => {{
      if (demoTimer) {{ clearInterval(demoTimer); demoTimer = null; }}
      disc.classList.add('spinning');
    }});
    player.addEventListener('pause', () => disc.classList.remove('spinning'));
    player.addEventListener('ended', () => disc.classList.remove('spinning'));
    player.addEventListener('timeupdate', () => highlightAt(player.currentTime));

    function toggleSpin() {{
      if (player.readyState >= 2) {{
        if (player.paused) player.play(); else player.pause();
        return;
      }}
      const spinning = disc.classList.toggle('spinning');
      if (spinning) {{
        demoTimer = setInterval(() => {{
          demoSec = (demoSec + 0.25) % {max(4.0, blueprint.duration_seconds())};
          highlightAt(demoSec);
        }}, 250);
      }} else if (demoTimer) {{
        clearInterval(demoTimer);
        demoTimer = null;
      }}
    }}

    function seekLine(sec, el) {{
      demoSec = sec;
      highlightAt(sec);
      if (player.readyState >= 1) {{
        player.currentTime = sec;
        player.play().catch(() => {{}});
      }}
    }}
    highlightAt(0);
  </script>
</body>
</html>
"""


def _replace_directory_contents(parent, stage: str, target: str, stage_id, target_id) -> None:
    """Publish a verified staging directory, retaining the previous export for rollback."""
    backup = f".export_bak_{uuid.uuid4().hex}"
    replace_session_entry(parent, target, backup, directory=True, replace=False, expected=target_id)
    try:
        replace_session_entry(parent, stage, target, directory=True, replace=False, expected=stage_id)
    except Exception:
        replace_session_entry(parent, backup, target, directory=True, replace=False, expected=target_id)
        raise
    parent.remove(backup, expected=target_id, recursive=True)


def export_project_bundle(
    blueprint: WishBlueprint,
    export_dir: str | Path,
    source_audio_dir: str | Path | None = None,
    sample_rate: int = DEFAULT_SAMPLE_RATE,
    create_zip: bool = True,
    *,
    engine_mode: str = "symbolic_whitebox",
    source_render_credential: dict[str, Any] | None = None,
    audio_router: AudioEngineRouter | None = None,
    publish_in_place: bool = True,
    active_variant: str = "A",
    generation_id: str = "",
) -> dict[str, Any]:
    """Exports full multi-format commercial song package using manifest-verified staging and strict release gating.

    Guarantees:
    - Copies ONLY explicitly verified manifest files when reusing audio (never copies stray directory files).
    - Re-verifies staged WAVs, canonical stems, and SHA-256 digests before packing the release ZIP.
    - Blocks release ZIP if QA fails or the active variant has a collision or missing reference.
    - When `publish_in_place=False`, writes strictly inside the caller's private staging directory `export_dir`
      so the caller can promote the immutable generation atomically inside `ProjectStore.commit_artifacts`.
    """
    out_dir = Path(os.path.abspath(export_dir))
    slug = _slugify(blueprint.title)
    bp_hash = compute_blueprint_hash(blueprint)
    target_sr = int(sample_rate)

    paths = ExitStack()
    stage_pin = ExitStack()
    stage_id = None

    reused_audio = False
    reuse_reason = "no_source_audio_dir"
    actual_engine = engine_mode

    try:
        if publish_in_place:
            parent = paths.enter_context(directory_session(out_dir.parent, create=True))
            with parent.directory((out_dir.name,), create=True) as target:
                target_id = target.identity
            stage_dir = out_dir.parent / f".export_stage_{uuid.uuid4().hex}"
            stage_id = stage_pin.enter_context(parent.new_directory(stage_dir.name)).identity
        else:
            stage_dir = out_dir
            paths.enter_context(directory_session(out_dir, create=True))
        stage_master = stage_dir / "master.wav"

        # 1. Verify source_audio_dir credential before reusing; copy ONLY verified manifest files one-by-one!
        if source_audio_dir is not None:
            with ExitStack() as source_scope:
                src_root = Path(os.path.abspath(source_audio_dir))
                try:
                    source_scope.enter_context(directory_session(src_root))
                except (OSError, ValueError):
                    reuse_reason = "audio_dir_missing_or_unsafe"
                else:
                    ok, reason, verified_cred = verify_render_credential_detailed(
                        source_audio_dir,
                        expected_blueprint_hash=bp_hash,
                        expected_sample_rate=target_sr,
                        expected_engine_mode=engine_mode,
                        credential=source_render_credential,
                        require_game_layers=bool(blueprint.game_loop_mode),
                    )
                    reuse_reason = reason
                    if ok and verified_cred is not None:
                        safe_copy_file_verified(
                            src_root,
                            "master.wav",
                            stage_dir,
                            "master.wav",
                            expected_sha256=str(verified_cred["master"]["sha256"]),
                        )
                        safe_mkdir_within(stage_dir, "stems")
                        for stem_name in REQUIRED_STEM_NAMES:
                            srec = (verified_cred.get("stems") or {}).get(stem_name)
                            if not isinstance(srec, dict):
                                raise ValueError(f"Verified credential missing required stem '{stem_name}'.")
                            srel = f"stems/{stem_name}.wav"
                            safe_copy_file_verified(
                                src_root,
                                srel,
                                stage_dir,
                                srel,
                                expected_sha256=str(srec["sha256"]),
                            )
                        if blueprint.game_loop_mode:
                            safe_mkdir_within(stage_dir, "game_layers")
                            for lname in REQUIRED_GAME_LAYER_NAMES:
                                lrec = (verified_cred.get("game_layers") or {}).get(lname)
                                if not isinstance(lrec, dict):
                                    raise ValueError(f"Verified credential missing required game layer '{lname}'.")
                                lrel = f"game_layers/{lname}.wav"
                                safe_copy_file_verified(
                                    src_root,
                                    lrel,
                                    stage_dir,
                                    lrel,
                                    expected_sha256=str(lrec["sha256"]),
                                )
                        actual_engine = str(verified_cred.get("engine_mode") or engine_mode)
                        reused_audio = True

        if not reused_audio:
            router = audio_router or AudioEngineRouter()
            render_res = router.render_project_audio(
                blueprint=blueprint,
                output_dir=stage_dir,
                engine_mode=engine_mode,
                sample_rate=target_sr,
                fallback_to_whitebox=True,
            )
            actual_engine = str(render_res.get("engine", "symbolic_whitebox"))

        export_credential = build_render_credential(
            blueprint=blueprint,
            audio_dir=stage_dir,
            engine_mode=actual_engine,
            requested_engine=engine_mode,
            sample_rate=target_sr,
            scope="export",
            generation_id=generation_id,
            active_variant=active_variant,
        )
        actual_sr = int(export_credential["sample_rate"])

        # Re-verify staged master + required stems + optional game layers before QA & packaging
        stage_ok, stage_reason, _ = verify_render_credential_detailed(
            stage_dir,
            expected_blueprint_hash=bp_hash,
            expected_sample_rate=actual_sr,
            expected_engine_mode=actual_engine,
            credential=export_credential,
            require_game_layers=bool(blueprint.game_loop_mode),
        )
        if not stage_ok:
            raise RuntimeError(f"Staged export audio failed integrity verification: {stage_reason}")

        # 2. Run 4-Gate deterministic QA audit against the freshly staged master.wav
        try:
            qa_report = run_audio_qa_gate(blueprint=blueprint, audio_or_wav_path=stage_master, sample_rate=actual_sr)
        except Exception as exc:
            raise QAEvaluationError(f"4-Gate QA evaluation raised an exception: {exc}") from exc

        safe_write_text_atomic(
            stage_dir,
            "qa_report.json",
            json.dumps(qa_report.to_dict(), ensure_ascii=False, indent=2),
        )

        # 3. Export SMF Format 1 multi-track MIDI via verified atomic write
        midi_bytes = build_blueprint_midi_bytes(blueprint)
        safe_write_via_callback_atomic(stage_dir, "song.mid", lambda fh: fh.write(midi_bytes))

        # 4. Export Blueprint JSON & Prompt Tags TXT
        safe_write_text_atomic(
            stage_dir,
            "blueprint.json",
            json.dumps(blueprint.to_dict(), ensure_ascii=False, indent=2),
        )

        lyrics_dump = "\n".join(
            f"[{sec.kind}] " + " / ".join(sec.lyrics_lines)
            for sec in blueprint.sections
            if sec.lyrics_lines
        )
        safe_write_text_atomic(
            stage_dir,
            "prompt_tags.txt",
            f"Title: {blueprint.title}\nPrompt Tags: {blueprint.prompt_tags_export}\n\n{lyrics_dump}\n",
        )

        # 5. Export A4 Lead Sheet HTML & Rotating Vinyl Lyric Card HTML
        safe_write_text_atomic(
            stage_dir,
            "lead_sheet.html",
            render_lead_sheet_html(blueprint, qa_report=qa_report),
        )
        safe_write_text_atomic(
            stage_dir,
            "lyric_card.html",
            render_vinyl_lyric_card_html(blueprint, audio_filename="master.wav", qa_report=qa_report),
        )

        # 6. Gate release qualification strictly on 4-Gate QA AND per-variant originality guard (P1-07)
        orig_guard = blueprint.provenance.get("originality_guard") or {}
        orig_status = str(orig_guard.get("status") or "not_applicable")
        originality_blocked = orig_status in ("collision", "review_required")

        zip_filename = ""
        release_zip_blocked = False
        release_block_reasons: list[str] = []
        if not qa_report.passed:
            release_block_reasons.extend(list(qa_report.warnings) or ["One or more 4-Gate QA checks failed."])
        if orig_status == "collision":
            release_block_reasons.append(
                f"[Originality Guard] Variant '{active_variant}' melody collided with reference StyleDNA "
                f"(overlap={orig_guard.get('overlap_ratio')}, max_run={orig_guard.get('max_consecutive_match')}); "
                "draft preserved, release ZIP withheld."
            )
        elif orig_status == "review_required":
            release_block_reasons.append(
                f"[Originality Guard] Variant '{active_variant}' could not load its reference StyleDNA. "
                "Review required before release."
            )

        release_qualified = bool(qa_report.passed and not originality_blocked)
        if create_zip:
            if release_qualified:
                zip_filename = f"{slug}_bundle.zip"
            else:
                release_zip_blocked = True

        export_credential["qa_passed"] = bool(qa_report.passed)
        export_credential["originality_status"] = orig_status
        export_credential["originality_blocked"] = originality_blocked
        export_credential["release_qualified"] = bool(release_qualified and (not create_zip or bool(zip_filename)))
        export_credential["release_block_reasons"] = list(release_block_reasons)
        export_credential["bundle_zip_rel"] = zip_filename
        safe_write_text_atomic(
            stage_dir,
            "render_manifest.json",
            json.dumps(export_credential, ensure_ascii=False, indent=2),
        )

        # 7. Build explicit verified allowlist of members (ZERO blind directory rglob!)
        allowed_rels: list[str] = [
            "blueprint.json",
            "lead_sheet.html",
            "lyric_card.html",
            "master.wav",
            "prompt_tags.txt",
            "qa_report.json",
            "render_manifest.json",
            "song.mid",
        ]
        for stem_name in sorted((export_credential.get("stems") or {}).keys()):
            allowed_rels.append(f"stems/{stem_name}.wav")
        for layer_name in sorted((export_credential.get("game_layers") or {}).keys()):
            allowed_rels.append(f"game_layers/{layer_name}.wav")

        manifest_files: list[dict[str, Any]] = []
        verified_member_bytes: list[tuple[str, bytes]] = []
        for rel in sorted(allowed_rels):
            data = safe_read_bytes(stage_dir, rel)
            sha_full = hashlib.sha256(data).hexdigest()
            manifest_files.append({"path": rel, "bytes": len(data), "sha256_16": sha_full[:16]})
            verified_member_bytes.append((rel, data))

        if create_zip and zip_filename:
            def _write_zip(fh: Any) -> None:
                with zipfile.ZipFile(fh, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for rel, data in verified_member_bytes:
                        zf.writestr(rel, data)

            safe_write_via_callback_atomic(stage_dir, zip_filename, _write_zip)

        # 8. Publish staged files cleanly into `out_dir` ONLY in standalone in-place mode
        if publish_in_place:
            stage_pin.close()
            _replace_directory_contents(parent, stage_dir.name, out_dir.name, stage_id, target_id)
    finally:
        stage_pin.close()
        try:
            if stage_id is not None:
                parent.remove(stage_dir.name, expected=stage_id, recursive=True)
        except FileNotFoundError:
            pass
        finally:
            paths.close()

    final_zip_path = str(out_dir / zip_filename) if zip_filename else ""
    return {
        "export_dir": str(out_dir),
        "generation_id": str(generation_id or ""),
        "master_wav": str(out_dir / "master.wav"),
        "midi_path": str(out_dir / "song.mid"),
        "lead_sheet_html": str(out_dir / "lead_sheet.html"),
        "lyric_card_html": str(out_dir / "lyric_card.html"),
        "blueprint_json": str(out_dir / "blueprint.json"),
        "prompt_tags_txt": str(out_dir / "prompt_tags.txt"),
        "qa_report_json": str(out_dir / "qa_report.json"),
        "render_manifest_json": str(out_dir / "render_manifest.json"),
        "bundle_zip": final_zip_path,
        "release_qualified": bool(export_credential["release_qualified"]),
        "release_zip_blocked": release_zip_blocked,
        "release_block_reasons": release_block_reasons,
        "originality_status": orig_status,
        "originality_blocked": originality_blocked,
        "reused_verified_audio": reused_audio,
        "reuse_check_reason": reuse_reason,
        "render_credential": export_credential,
        "qa_report": qa_report.to_dict(),
        "manifest": manifest_files,
    }
