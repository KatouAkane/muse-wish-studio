"""Declarative `.musepack.json` Genre & Style Pack SDK Loader (MIT Clean-Room)."""

from __future__ import annotations

import json
import math
import re
from pathlib import Path
from typing import Any

from .instrument_catalog import DRUM_LANES, INSTRUMENT_CATALOG, PROMPT_TAG_BY_INSTRUMENT
from .lyric_style_linter import lint_lyrics_lines
from .models import MAX_DYNAMIC_TRACKS
from .prosody_guard import NOTE_TO_PC, SCALE_SEMITONES, split_japanese_morae
from .safe_fs import safe_read_text

DEFAULT_PACKS_DIR = Path(__file__).resolve().parent.parent / "packs"


def _read_pack(path: Path) -> dict[str, Any]:
    data = json.loads(safe_read_text(path.parent, path.name, max_bytes=1024 * 1024, encoding="utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("曲风包根节点必须为对象")
    return data


def validate_pack(data: dict[str, Any]) -> list[str]:
    """Return all schema, catalogue and lyric errors without loading the pack into a project."""
    from .wish_composer import CHORD_QUALITY_INTERVALS

    errors = []
    if not isinstance(data, dict):
        return ["曲风包根节点必须为对象"]
    if not re.fullmatch(r"[a-z0-9_]{1,64}", str(data.get("id", ""))):
        errors.append("id 仅允许小写字母、数字及下划线")
    if data.get("license") != "MIT":
        errors.append("license 必须为 MIT")
    for field in ("name", "prompt_tags", "version"):
        if not isinstance(data.get(field), str) or not data[field].strip():
            errors.append(f"{field} 不能为空")
    bpm, limits = data.get("default_bpm"), data.get("bpm_range")
    if not (type(bpm) is int and isinstance(limits, list) and len(limits) == 2
            and all(type(x) is int for x in limits) and 48 <= limits[0] <= bpm <= limits[1] <= 220):
        errors.append("default_bpm 和 bpm_range 须在 48..220 内且上下限有序")
    swing = data.get("swing_ratio")
    if type(swing) not in (int, float) or not 0 <= swing <= 0.5:
        errors.append("swing_ratio 须在 0..0.5 内")
    if str(data.get("default_key")) not in NOTE_TO_PC or str(data.get("scale_mode")) not in SCALE_SEMITONES:
        errors.append("default_key 或 scale_mode 不受支持")
    instruments = data.get("instruments")
    for role, entries in INSTRUMENT_CATALOG.items():
        if not isinstance(instruments, dict) or instruments.get(role) not in [e["id"] for e in entries]:
            errors.append(f"instruments.{role} 缺失或音色不匹配")
    ensemble = data.get("ensemble", [])
    if not isinstance(ensemble, list) or len(ensemble) > MAX_DYNAMIC_TRACKS - len(INSTRUMENT_CATALOG):
        errors.append("ensemble 类型或数量错误")
    else:
        names = set(INSTRUMENT_CATALOG)
        for index, spec in enumerate(ensemble):
            if not isinstance(spec, dict):
                errors.append(f"ensemble.{index} 必须为对象")
                continue
            name = str(spec.get("name", ""))
            if name in names or not re.fullmatch(r"[A-Za-z0-9_-]{1,40}", name):
                errors.append(f"ensemble.{index}.name 重复或非法")
            names.add(name)
            if str(spec.get("instrument")) not in PROMPT_TAG_BY_INSTRUMENT:
                errors.append(f"ensemble.{index}.instrument 未注册")
            for field in ("gain_db", "pan", "reverb_send", "sidechain_duck", "eq_low_db", "eq_mid_db", "eq_high_db"):
                value = spec.get(field, 0)
                if type(value) not in (int, float) or not -120 <= value <= 120 or not math.isfinite(value):
                    errors.append(f"ensemble.{index}.{field} 超出范围")
    progressions = data.get("progressions")
    for variant in "ABC":
        chords = progressions.get(variant) if isinstance(progressions, dict) else None
        if not isinstance(chords, list) or not chords:
            errors.append(f"progressions.{variant} 缺失")
            continue
        for chord in chords:
            match = re.fullmatch(r"([A-G][#b]?)([^/]*)(?:/[A-G][#b]?)?", str(chord))
            if not match or match[1] not in NOTE_TO_PC or match[2] not in CHORD_QUALITY_INTERVALS:
                errors.append(f"progressions.{variant} 和弦非法 {chord}")
    patterns = data.get("drum_patterns")
    for section in ("Verse", "Chorus"):
        grid = patterns.get(section) if isinstance(patterns, dict) else None
        if not isinstance(grid, dict) or not set(DRUM_LANES[:5]).issubset(grid):
            errors.append(f"drum_patterns.{section} 缺少基础鼓轨")
            continue
        for name, row in grid.items():
            if name not in DRUM_LANES or not isinstance(row, list) or len(row) != 16 or any(
                type(step) is not int or step not in (0, 1) for step in row
            ):
                errors.append(f"drum_patterns.{section}.{name} 应为 16 步二值鼓轨")
    lyrics = data.get("sample_lyrics")
    for lang in ("zh", "ja", "en"):
        lines = lyrics.get(lang) if isinstance(lyrics, dict) else None
        if not isinstance(lines, list) or not lines or not all(isinstance(s, str) and s.strip() for s in lines):
            errors.append(f"sample_lyrics.{lang} 缺失或存在空行")
        elif not lint_lyrics_lines(lines)["passed"]:
            errors.append(f"sample_lyrics.{lang} 未通过歌词检查")
        elif lang == "ja":
            pending = {m for line in lines for m, phon, _ in split_japanese_morae(line) if phon.startswith("?")}
            if pending:
                errors.append(f"sample_lyrics.ja 缺少假名注音 {''.join(sorted(pending))}")
    return errors


def validate_pack_files(path: Path) -> dict[str, Any]:
    files = sorted(path.glob("*.musepack.json")) if path.is_dir() else [path]
    reports = []
    seen = set()
    for file in files:
        try:
            data = _read_pack(file)
            errors = validate_pack(data)
            pack_id = str(data.get("id", ""))
            if pack_id in seen:
                errors.append(f"重复 id {pack_id}")
            seen.add(pack_id)
        except (OSError, ValueError, RecursionError) as exc:
            errors = [str(exc)]
        reports.append({"file": file.name, "passed": not errors, "errors": errors})
    return {"passed": bool(reports) and all(row["passed"] for row in reports), "count": len(reports), "packs": reports}


class PackRegistry:
    """Discovers and hot-loads `.musepack.json` packs from disk."""

    def __init__(self, packs_dir: str | Path | None = None) -> None:
        self.packs_dir = Path(packs_dir) if packs_dir else DEFAULT_PACKS_DIR
        self._cache: dict[str, dict[str, Any]] = {}
        self.reload()

    def reload(self) -> dict[str, dict[str, Any]]:
        self._cache.clear()
        if not self.packs_dir.exists():
            return self._cache
        for p in sorted(self.packs_dir.glob("*.musepack.json")):
            data = _read_pack(p)
            pack_id = str(data.get("id") or p.stem.replace(".musepack", ""))
            data["id"] = pack_id
            data["_source_path"] = str(p)
            self._cache[pack_id] = data
        return self._cache

    def list_packs(self) -> list[dict[str, Any]]:
        if not self._cache:
            self.reload()
        return [
            {
                "id": pid,
                "name": p.get("name", pid),
                "default_bpm": p.get("default_bpm", 108),
                "default_key": p.get("default_key", "C"),
                "scale_mode": p.get("scale_mode", "major"),
                "game_loop_default": bool(p.get("game_loop_default", False)),
                "prompt_tags": p.get("prompt_tags", ""),
            }
            for pid, p in self._cache.items()
        ]

    def get_pack(self, pack_id: str) -> dict[str, Any]:
        if not self._cache:
            self.reload()
        if pack_id in self._cache:
            return self._cache[pack_id]
        if self._cache:
            return self._cache.get("citypop_1984") or next(iter(self._cache.values()))
        raise FileNotFoundError(f"No .musepack.json found in {self.packs_dir}")

    def infer_pack_from_wish(self, wish_text: str, game_loop_mode: bool = False) -> str:
        if not self._cache:
            self.reload()
        t = wish_text.lower()
        if game_loop_mode and "fantasy_game_suite" in self._cache and not any(
            word in t for word in ("街机", "8-bit", "8bit", "chiptune", "红白机", "arcade")
        ):
            return "fantasy_game_suite"
        keyword_map = [
            ("chiptune_arcade_loop", ["街机", "8-bit", "8bit", "chiptune", "红白机", "arcade"]),
            ("bossa_jazz_cafe", ["波萨诺瓦", "波萨", "巴萨诺瓦", "咖啡爵士", "bossa", "cafe jazz"]),
            ("lofi_tape_study", ["低保真", "学习伴奏", "磁带自习", "lo-fi", "lofi", "lo fi"]),
            ("cinematic_orchestral", ["电影配乐", "管弦乐", "交响乐", "cinematic", "orchestral"]),
            ("neo_cantopop_ballad", ["粤语", "粤歌", "港风", "港乐", "cantopop"]),
            ("acoustic_fingerstyle", ["指弹", "指彈", "fingerstyle", "fingerpicking"]),
            ("fantasy_game_suite", ["游戏", "rpg", "boss", "探索", "战斗", "遗迹", "game", "bgm", "loop", "ost"]),
            ("oriental_pentatonic_rnb", ["国风", "古风", "江南", "五声", "茶", "竹", "烟雨", "r&b", "rnb", "oriental", "pentatonic"]),
            ("jrock_shinkai_sprint", ["摇滚", "疾走", "动漫", "热血", "青春", "j-rock", "jrock", "anime", "rock", "放学"]),
            ("indie_folk_ballad", ["民谣", "木吉他", "叙事", "站台", "毕业", "安静", "folk", "acoustic", "ballad"]),
            ("cyber_synthwave_drive", ["赛博", "合成波", "电子", "高架", "午夜", "synthwave", "cyber", "electronic", "80s"]),
            ("citypop_1984", ["city pop", "citypop", "昭和", "海风", "末班", "电车", "夏夜", "tokyo", "funk"]),
        ]
        for pid, kws in keyword_map:
            if pid in self._cache and any(kw in t for kw in kws):
                return pid
        return "citypop_1984" if "citypop_1984" in self._cache else next(iter(self._cache))
