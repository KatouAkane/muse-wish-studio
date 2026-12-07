"""Declarative `.musepack.json` Genre & Style Pack SDK Loader (MIT Clean-Room)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

DEFAULT_PACKS_DIR = Path(__file__).resolve().parent.parent / "packs"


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
            data = json.loads(p.read_text(encoding="utf-8"))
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
            return next(iter(self._cache.values()))
        raise FileNotFoundError(f"No .musepack.json found in {self.packs_dir}")

    def infer_pack_from_wish(self, wish_text: str, game_loop_mode: bool = False) -> str:
        if not self._cache:
            self.reload()
        if game_loop_mode and "fantasy_game_suite" in self._cache:
            return "fantasy_game_suite"
        t = wish_text.lower()
        keyword_map = [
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
