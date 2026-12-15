"""Live Co-Pilot Director Engine, SSE Real-Time Event Bus & 10-Step Undo Stack (100% MIT).

Powers the "Left-Chat Idea -> Right-Pane Live DAW Operation" workflow:
1. `LiveCoPilotHub`: Thread-safe `<10ms` SSE event broadcaster (`asyncio.Queue` via `call_soon_threadsafe`)
   + bounded ring buffer for instant polling fallback + Right-Pane UI focus tracker + 10-step Undo snapshots.
2. `apply_director_action`: Rich, deterministic arrangement & mixer mutations (`add_track`, `remove_track`,
   `mix_track`, `add_section`, `duplicate_section`, `remove_section`, `move_section`, `resize_section`,
   `modulate_section`, `change_form`, `focus_ui`), strictly respecting `section.locked = True`.
"""

from __future__ import annotations

import asyncio
import copy
import re
import threading
import uuid
from collections import deque
from typing import Any

from .instrument_catalog import PROMPT_TAG_BY_INSTRUMENT
from .models import (
    MAX_DYNAMIC_TRACKS,
    SectionSpec,
    TrackMixSpec,
    WishBlueprint,
    infer_track_role,
    utc_now_iso,
)
from .pack_loader import PackRegistry
from .wish_composer import (
    build_song_form_plan,
    compose_section_lego,
    populate_single_track_across_sections,
    transpose_chord_symbol,
)

CANONICAL_TRACKS: frozenset[str] = frozenset({"vocal", "chords", "bass", "drums", "arp"})
MAX_UNDO_STEPS = 10


class LiveCoPilotHub:
    """Coordinates real-time Left-Chat (`agy`) <-> Right-Pane (`:8765` Web DAW) state & undo history."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._seq: int = 0
        self._recent_events: deque[dict[str, Any]] = deque(maxlen=64)
        self._subscribers: list[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]] = []
        self._ui_focus: dict[str, Any] = {
            "project_id": "",
            "active_section_id": "",
            "active_tab": "structure",
            "updated_at": utc_now_iso(),
        }
        self._undo_stacks: dict[str, deque[dict[str, Any]]] = {}

    def update_ui_focus(
        self,
        *,
        project_id: str | None = None,
        active_section_id: str | None = None,
        active_tab: str | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            if project_id is not None:
                self._ui_focus["project_id"] = str(project_id).strip()
            if active_section_id is not None:
                self._ui_focus["active_section_id"] = str(active_section_id).strip()
            if active_tab is not None and active_tab in ("structure", "lyrics", "pianoroll", "preview"):
                self._ui_focus["active_tab"] = active_tab
            self._ui_focus["updated_at"] = utc_now_iso()
            return dict(self._ui_focus)

    def get_ui_focus(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._ui_focus)

    def push_undo_snapshot(
        self,
        project_id: str,
        blueprint: WishBlueprint,
        *,
        active_variant: str = "A",
        engine_mode: str = "symbolic_whitebox",
        summary: str = "agy edit",
    ) -> int:
        snap = {
            "summary": summary,
            "blueprint": blueprint.to_dict(),
            "active_variant": active_variant,
            "engine_mode": engine_mode,
            "saved_at": utc_now_iso(),
        }
        with self._lock:
            stack = self._undo_stacks.setdefault(project_id, deque(maxlen=MAX_UNDO_STEPS))
            stack.append(snap)
            return len(stack)

    def pop_undo_snapshot(self, project_id: str) -> dict[str, Any] | None:
        with self._lock:
            stack = self._undo_stacks.get(project_id)
            if not stack:
                return None
            return stack.pop()

    def undo_depth(self, project_id: str) -> int:
        with self._lock:
            stack = self._undo_stacks.get(project_id)
            return len(stack) if stack else 0

    def publish(self, event_type: str, payload: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            self._seq += 1
            evt = {
                "seq": self._seq,
                "type": event_type,
                "timestamp": utc_now_iso(),
                **payload,
            }
            self._recent_events.append(evt)
            subs = list(self._subscribers)

        for loop, queue in subs:
            try:
                loop.call_soon_threadsafe(self._safe_put_nowait, queue, evt)
            except RuntimeError:
                pass
        return evt

    @staticmethod
    def _safe_put_nowait(queue: asyncio.Queue[dict[str, Any]], evt: dict[str, Any]) -> None:
        if queue.full():
            try:
                queue.get_nowait()
            except asyncio.QueueEmpty:
                pass
        try:
            queue.put_nowait(evt)
        except asyncio.QueueFull:
            pass

    def poll_since(self, since_seq: int = 0) -> dict[str, Any]:
        with self._lock:
            events = [e for e in self._recent_events if int(e["seq"]) > int(since_seq)]
            return {
                "current_seq": self._seq,
                "ui_focus": dict(self._ui_focus),
                "events": events,
            }

    def subscribe(self, loop: asyncio.AbstractEventLoop) -> tuple[int, dict[str, Any], asyncio.Queue[dict[str, Any]]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
        with self._lock:
            self._subscribers.append((loop, q))
            return self._seq, dict(self._ui_focus), q

    def unsubscribe(self, queue: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            self._subscribers = [(lp, q) for lp, q in self._subscribers if q is not queue]


def _slugify_track_id(raw: str, existing: set[str]) -> str:
    clean = re.sub(r"[^a-zA-Z0-9_-]+", "_", (raw or "").strip().lower()).strip("_")
    if not clean:
        clean = "custom_track"
    clean = clean[:28]
    if clean not in existing:
        return clean
    idx = 2
    while f"{clean}_{idx}" in existing:
        idx += 1
    return f"{clean}_{idx}"


def apply_director_action(
    blueprint: WishBlueprint,
    action_spec: dict[str, Any],
    *,
    packs_dir: str | None = None,
) -> tuple[WishBlueprint, dict[str, Any]]:
    """Executes one structured director command on a copy of `blueprint` and returns `(updated_bp, report)`."""
    updated = WishBlueprint.from_dict(blueprint.to_dict())
    act = str(action_spec.get("action", "")).strip().lower()
    reg = PackRegistry(packs_dir)
    pack = reg.get_pack(updated.genre_pack_id)

    if act == "playwright":
        from .lyric_playwright import lines
        themes, hook = action_spec.get("themes") or {}, action_spec.get("hook")
        if hook and (len(hook)>16 or any(abs(x)>12 for x in hook)):
            raise ValueError("无效动机音程")
        changed = []
        for i, sec in enumerate(updated.sections):
            theme = themes.get(sec.id, themes.get(sec.kind,""))
            rewrite = theme or (sec.lyrics_lines and action_spec.get("rhyme"))
            if sec.locked or not (rewrite or hook and sec.kind=="Chorus"):
                continue
            words = lines(updated.wish_text,updated.language_mode,sec.kind,sec.id,sec.bars,
                          updated.genre_pack_id,action_spec.get("rhyme") or "",theme) if rewrite else sec.lyrics_lines
            offset = sec.key_offset_semitones
            new = compose_section_lego(sec.id,sec.kind,sec.label,sec.bars,sec.energy,
                [transpose_chord_symbol(c["symbol"],-offset) for c in sec.chords], pack,updated.key_root,
                updated.scale_mode,updated.language_mode,updated.wish_text,"director",
                hook if sec.kind=="Chorus" else None,words,offset,updated.tracks_mix,updated.time_sig)
            sec.lyrics_lines,sec.lyric_tokens = new.lyrics_lines,new.lyric_tokens
            sec.melody_notes,sec.pattern_dsl = new.melody_notes,new.pattern_dsl
            changed.append(sec.id)
        if not changed:
            raise ValueError("没有匹配的可编辑段落")
        return updated,dict(action=act,modified=True,summary=f"改写 {len(changed)} 段词曲",
                            focus_tab="lyrics",highlight_section_id=changed[0],highlight_track="vocal",
                            auto_audition=bool(action_spec.get("auto_audition",True)))
    if act == "performance":
        from .models import COMPING, TECHNIQUES, choice
        text = action_spec.get("instruction") or ""
        style, voice = action_spec.get("comping_style"), action_spec.get("technique")
        for key, value in zip(("自动", "铺底", "琶音", "指弹", "扫弦", "切分", "闷音"), COMPING):
            if key in text or value in text:
                style = value
        for key, value in zip(("自然", "气声", "真声", "假音"), TECHNIQUES):
            if key in text or value in text:
                voice = value
        sid = action_spec.get("section_id")
        kind = next((k for word, k in (("副歌", "Chorus"), ("主歌", "Verse"), ("桥段", "Bridge"))
                     if word in text), None)
        targets = [sec for sec in updated.sections if not sec.locked and
                   (sec.id == sid if sid else not kind or sec.kind == kind)]
        if not targets or not (style or voice):
            raise ValueError("请指定可编辑段落及伴奏织体或演唱技法")
        for sec in targets:
            if style:
                sec.comping_style = choice(style, COMPING)
            if voice:
                for token in sec.lyric_tokens:
                    token.technique = choice(voice, TECHNIQUES)
        return updated, dict(modified=True, action=act, summary=f"已更新 {len(targets)} 段演奏与唱法",
                             focus_tab="structure", highlight_section_id=targets[0].id, highlight_track="",
                             auto_audition=bool(action_spec.get("auto_audition", True)))

    if act == "focus_ui":
        tab = str(action_spec.get("focus_tab") or "structure")
        sec_id = str(action_spec.get("section_id") or "")
        return updated, {
            "modified": False,
            "action": act,
            "summary": str(action_spec.get("summary") or f"切换右侧视图至 {tab}"),
            "focus_tab": tab,
            "highlight_section_id": sec_id,
            "highlight_track": str(action_spec.get("track_name") or ""),
            "auto_audition": bool(action_spec.get("auto_audition", False)),
        }

    if act == "add_track":
        if len(updated.tracks_mix) >= MAX_DYNAMIC_TRACKS:
            raise ValueError(f"Maximum dynamic track limit ({MAX_DYNAMIC_TRACKS}) reached.")
        inst_id = str(action_spec.get("instrument") or "violin_solo").strip()
        if inst_id not in PROMPT_TAG_BY_INSTRUMENT:
            raise ValueError(f"Unknown instrument '{inst_id}'.")
        existing_names = {t.name for t in updated.tracks_mix}
        req_name = str(action_spec.get("track_name") or inst_id)
        t_name = _slugify_track_id(req_name, existing_names)
        role = infer_track_role(t_name, str(action_spec.get("role") or ""))
        if role == "custom":
            # Infer smart musical role from instrument family when adding custom tracks
            if "sax" in inst_id or "violin" in inst_id or "erhu" in inst_id or "flute" in inst_id or "trumpet" in inst_id:
                role = "lead_solo"
            elif "strings" in inst_id or "pad" in inst_id or "brass" in inst_id or "organ" in inst_id or "accordion" in inst_id:
                role = "pad"
            elif "guitar" in inst_id or "piano" in inst_id or "rhodes" in inst_id:
                role = "rhythm"
            elif "bass" in inst_id or "cello" in inst_id:
                role = "bass"
            elif "kit" in inst_id or "drums" in inst_id or "linn" in inst_id or "toms" in inst_id or "pocket" in inst_id:
                role = "perc"
            elif "choir" in inst_id or "pop" in inst_id or "rnb" in inst_id:
                role = "harmony"
            else:
                role = "arp"

        label = str(action_spec.get("label") or f"{inst_id} ({role})").strip()
        new_spec = TrackMixSpec(
            name=t_name,
            label=label,
            instrument=inst_id,
            gain_db=float(action_spec.get("gain_db", -2.5)),
            pan=max(-1.0, min(1.0, float(action_spec.get("pan", 0.18 if len(updated.tracks_mix) % 2 == 0 else -0.18)))),
            reverb_send=max(0.0, min(1.0, float(action_spec.get("reverb_send", 0.32)))),
            sidechain_duck=max(0.0, min(0.95, float(action_spec.get("sidechain_duck", 0.18)))),
            role=role,
            active_sections=[str(x) for x in (action_spec.get("active_sections") or []) if str(x).strip()],
        )
        updated.tracks_mix.append(new_spec)
        for sec in updated.sections:
            if sec.locked:
                continue
            eff_bp_single = WishBlueprint.from_dict(updated.to_dict())
            eff_bp_single.sections = [sec]
            populate_single_track_across_sections(eff_bp_single, new_spec)
            sec.track_notes[t_name] = eff_bp_single.sections[0].track_notes.get(t_name, [])

        return updated, {
            "modified": True,
            "action": act,
            "summary": str(action_spec.get("summary") or f"新增音轨「{label}」({inst_id})，当前共 {len(updated.tracks_mix)} 轨"),
            "focus_tab": "structure",
            "highlight_track": t_name,
            "highlight_section_id": "",
            "auto_audition": bool(action_spec.get("auto_audition", True)),
        }

    if act == "remove_track":
        t_name = str(action_spec.get("track_name") or "").strip()
        if not t_name:
            raise ValueError("`track_name` is required for remove_track.")
        if t_name in CANONICAL_TRACKS:
            # Canonical core stems stay registered for 5-stem safety; mute them cleanly instead
            for tr in updated.tracks_mix:
                if tr.name == t_name:
                    tr.mute = True
            return updated, {
                "modified": True,
                "action": act,
                "summary": str(action_spec.get("summary") or f"已静音基础声部轨「{t_name}」"),
                "focus_tab": "structure",
                "highlight_track": t_name,
                "highlight_section_id": "",
                "auto_audition": False,
            }
        before = len(updated.tracks_mix)
        updated.tracks_mix = [t for t in updated.tracks_mix if t.name != t_name]
        if len(updated.tracks_mix) == before:
            raise ValueError(f"Track '{t_name}' not found.")
        for sec in updated.sections:
            if not sec.locked and t_name in sec.track_notes:
                sec.track_notes.pop(t_name, None)
        return updated, {
            "modified": True,
            "action": act,
            "summary": str(action_spec.get("summary") or f"已移除音轨「{t_name}」，当前共 {len(updated.tracks_mix)} 轨"),
            "focus_tab": "structure",
            "highlight_track": "",
            "highlight_section_id": "",
            "auto_audition": False,
        }

    if act in ("mix_track", "set_instrument"):
        t_name = str(action_spec.get("track_name") or "").strip()
        tr = next((t for t in updated.tracks_mix if t.name == t_name), None)
        if tr is None:
            raise ValueError(f"Track '{t_name}' not found.")
        changed_parts: list[str] = []
        if action_spec.get("instrument"):
            inst_id = str(action_spec["instrument"]).strip()
            if inst_id not in PROMPT_TAG_BY_INSTRUMENT:
                raise ValueError(f"Unknown instrument '{inst_id}'.")
            tr.instrument = inst_id
            changed_parts.append(f"音色→{inst_id}")
        for num_field, label_short, lo, hi in (
            ("gain_db", "音量", -36.0, 12.0),
            ("pan", "声像", -1.0, 1.0),
            ("eq_low_db", "低频EQ", -15.0, 15.0),
            ("eq_mid_db", "中频EQ", -15.0, 15.0),
            ("eq_high_db", "高频EQ", -15.0, 15.0),
            ("reverb_send", "混响", 0.0, 1.0),
            ("sidechain_duck", "侧链", 0.0, 0.95),
        ):
            if action_spec.get(num_field) is not None:
                val = max(lo, min(hi, float(action_spec[num_field])))
                setattr(tr, num_field, round(val, 3))
                changed_parts.append(f"{label_short}={val}")
        for bool_field in ("mute", "solo"):
            if action_spec.get(bool_field) is not None:
                setattr(tr, bool_field, bool(action_spec[bool_field]))
                changed_parts.append(f"{bool_field}={bool(action_spec[bool_field])}")
        if action_spec.get("label"):
            tr.label = str(action_spec["label"]).strip()
        if action_spec.get("active_sections") is not None:
            tr.active_sections = [str(x) for x in action_spec["active_sections"] if str(x).strip()]
        detail_str = "，".join(changed_parts) or "更新混音参数"
        return updated, {
            "modified": True,
            "action": act,
            "summary": str(action_spec.get("summary") or f"调整轨道「{tr.label}」：{detail_str}"),
            "focus_tab": "structure",
            "highlight_track": tr.name,
            "highlight_section_id": "",
            "auto_audition": bool(action_spec.get("auto_audition", True)),
        }

    if act == "add_section":
        kind = str(action_spec.get("kind") or "Chorus").strip()
        bars = max(2, min(32, int(action_spec.get("bars") or 8)))
        energy = max(0.15, min(0.99, float(action_spec.get("energy") or (0.88 if kind == "Chorus" else 0.58))))
        key_off = max(-6, min(6, int(action_spec.get("key_offset_semitones") or 0)))
        existing_ids = {s.id for s in updated.sections}
        new_id = _slugify_track_id(str(action_spec.get("new_section_id") or f"{kind.lower()}_{len(updated.sections) + 1}"), existing_ids)
        label = str(action_spec.get("label") or f"{kind} ({bars}B)").strip()
        progs = pack.get("progressions", {})
        chord_syms = list(action_spec.get("chord_symbols") or progs.get("B" if kind == "Chorus" else "A") or ["Cmaj7", "Am7", "Fmaj7", "G7"])
        lyrics_override = list(action_spec["lyrics_lines"]) if action_spec.get("lyrics_lines") is not None else None

        new_sec = compose_section_lego(
            section_id=new_id,
            kind=kind,
            label=label,
            bars=bars,
            energy=energy,
            chord_symbols=chord_syms,
            pack=pack,
            key_root=updated.key_root,
            scale_mode=updated.scale_mode,
            language_mode=updated.language_mode,
            wish_text=updated.wish_text,
            seed_tag=uuid.uuid4().hex[:4],
            existing_lyrics=lyrics_override,
            time_sig=updated.time_sig,
            key_offset_semitones=key_off,
            tracks_mix=updated.tracks_mix,
        )
        after_id = str(action_spec.get("after_section_id") or "").strip()
        ins_idx = next((i + 1 for i, s in enumerate(updated.sections) if s.id == after_id), len(updated.sections))
        updated.sections.insert(ins_idx, new_sec)
        updated.form_preset = "custom"
        return updated, {
            "modified": True,
            "action": act,
            "summary": str(action_spec.get("summary") or f"新增段落「{label}」（{bars} 小节，全曲现长 {updated.duration_seconds():.0f} 秒）"),
            "focus_tab": "structure",
            "highlight_section_id": new_id,
            "highlight_track": "",
            "auto_audition": bool(action_spec.get("auto_audition", True)),
        }

    if act == "duplicate_section":
        sec_id = str(action_spec.get("section_id") or "").strip()
        idx = next((i for i, s in enumerate(updated.sections) if s.id == sec_id), None)
        if idx is None:
            raise ValueError(f"Section '{sec_id}' not found.")
        src = updated.sections[idx]
        existing_ids = {s.id for s in updated.sections}
        dup_id = _slugify_track_id(f"{src.id}_copy", existing_ids)
        key_delta = int(action_spec.get("key_offset_delta") or 0)
        new_key_off = max(-6, min(6, src.key_offset_semitones + key_delta))
        if key_delta != 0:
            base_syms = [transpose_chord_symbol(str(c.get("symbol", "C")), -src.key_offset_semitones) for c in src.chords]
            dup_sec = compose_section_lego(
                section_id=dup_id,
                kind=src.kind,
                label=f"{src.label} (+{key_delta})" if key_delta > 0 else f"{src.label} ({key_delta})",
                bars=src.bars,
                energy=min(0.99, src.energy + 0.05),
                chord_symbols=base_syms,
                pack=pack,
                key_root=updated.key_root,
                scale_mode=updated.scale_mode,
                language_mode=updated.language_mode,
                wish_text=updated.wish_text,
                seed_tag=dup_id,
                existing_lyrics=list(src.lyrics_lines) if src.lyrics_lines else None,
                time_sig=updated.time_sig,
                key_offset_semitones=new_key_off,
                tracks_mix=updated.tracks_mix,
            )
        else:
            dup_sec = SectionSpec.from_dict(copy.deepcopy(src.to_dict()))
            dup_sec.id = dup_id
            dup_sec.label = f"{src.label} (II)"
            dup_sec.locked = False
        updated.sections.insert(idx + 1, dup_sec)
        updated.form_preset = "custom"
        return updated, {
            "modified": True,
            "action": act,
            "summary": str(action_spec.get("summary") or f"复制段落「{src.label}」→「{dup_sec.label}」（全曲 {updated.duration_seconds():.0f} 秒）"),
            "focus_tab": "structure",
            "highlight_section_id": dup_id,
            "highlight_track": "",
            "auto_audition": bool(action_spec.get("auto_audition", True)),
        }

    if act == "remove_section":
        sec_id = str(action_spec.get("section_id") or "").strip()
        if len(updated.sections) <= 1:
            raise ValueError("Cannot remove the last remaining section.")
        target = next((s for s in updated.sections if s.id == sec_id), None)
        if target is None:
            raise ValueError(f"Section '{sec_id}' not found.")
        if target.locked:
            raise ValueError(f"Section '{sec_id}' is locked (`locked=True`); unlock before removing.")
        updated.sections = [s for s in updated.sections if s.id != sec_id]
        updated.form_preset = "custom"
        return updated, {
            "modified": True,
            "action": act,
            "summary": str(action_spec.get("summary") or f"已删除段落「{target.label}」（全曲现长 {updated.duration_seconds():.0f} 秒）"),
            "focus_tab": "structure",
            "highlight_section_id": updated.sections[0].id,
            "highlight_track": "",
            "auto_audition": False,
        }

    if act == "move_section":
        sec_id = str(action_spec.get("section_id") or "").strip()
        direction = int(action_spec.get("direction") or -1)
        idx = next((i for i, s in enumerate(updated.sections) if s.id == sec_id), None)
        if idx is None:
            raise ValueError(f"Section '{sec_id}' not found.")
        new_idx = max(0, min(len(updated.sections) - 1, idx + (-1 if direction < 0 else 1)))
        if new_idx != idx:
            sec_obj = updated.sections.pop(idx)
            updated.sections.insert(new_idx, sec_obj)
            updated.form_preset = "custom"
        return updated, {
            "modified": new_idx != idx,
            "action": act,
            "summary": str(action_spec.get("summary") or f"移动段落「{sec_id}」至位置 #{new_idx + 1}"),
            "focus_tab": "structure",
            "highlight_section_id": sec_id,
            "highlight_track": "",
            "auto_audition": False,
        }

    if act in ("resize_section", "modulate_section"):
        sec_id = str(action_spec.get("section_id") or "").strip()
        idx = next((i for i, s in enumerate(updated.sections) if s.id == sec_id), None)
        if idx is None:
            raise ValueError(f"Section '{sec_id}' not found.")
        sec = updated.sections[idx]
        if sec.locked:
            raise ValueError(f"Section '{sec_id}' is locked (`locked=True`); unlock before editing.")
        next_bars = max(2, min(32, int(action_spec.get("bars") or sec.bars)))
        next_key_off = max(
            -6,
            min(
                6,
                int(action_spec["key_offset_semitones"])
                if action_spec.get("key_offset_semitones") is not None
                else sec.key_offset_semitones,
            ),
        )
        base_syms = [transpose_chord_symbol(str(c.get("symbol", "C")), -sec.key_offset_semitones) for c in sec.chords] or ["C", "Am", "F", "G"]
        rebuilt = compose_section_lego(
            section_id=sec.id,
            kind=sec.kind,
            label=sec.label,
            bars=next_bars,
            energy=float(action_spec.get("energy") or sec.energy),
            chord_symbols=base_syms,
            pack=pack,
            key_root=updated.key_root,
            scale_mode=updated.scale_mode,
            language_mode=updated.language_mode,
            wish_text=updated.wish_text,
            seed_tag=f"edit_{next_bars}_{next_key_off}",
            existing_lyrics=list(sec.lyrics_lines) if (sec.lyrics_lines and next_bars == sec.bars) else None,
            time_sig=updated.time_sig,
            key_offset_semitones=next_key_off,
            tracks_mix=updated.tracks_mix,
        )
        updated.sections[idx] = rebuilt
        desc = f"小节数→{next_bars}B" if act == "resize_section" else f"移调→{next_key_off:+d}半音"
        return updated, {
            "modified": True,
            "action": act,
            "summary": str(action_spec.get("summary") or f"更新段落「{sec.label}」：{desc}"),
            "focus_tab": "structure",
            "highlight_section_id": sec.id,
            "highlight_track": "",
            "auto_audition": bool(action_spec.get("auto_audition", True)),
        }

    if act == "change_form":
        locked_secs = [s for s in updated.sections if s.locked]
        if locked_secs:
            raise ValueError(
                f"Cannot rebuild full song form while sections {[s.id for s in locked_secs]} are locked; unlock them first."
            )
        target_preset = str(action_spec.get("form_preset") or "epic_5m30s").strip()
        target_dur = float(action_spec["target_duration_seconds"]) if action_spec.get("target_duration_seconds") else None
        progs = pack.get("progressions", {"A": ["Cmaj7", "Am7", "Fmaj7", "G7"]})
        p_a = list(progs.get("A") or ["Cmaj7", "Am7", "Fmaj7", "G7"])
        p_b = list(progs.get("B") or p_a)
        p_c = list(progs.get("C") or p_b)

        plan = build_song_form_plan(
            form_preset=target_preset,
            bpm=updated.bpm,
            mood_y=updated.mood_y,
            prog_primary=p_a,
            prog_chorus=p_b,
            prog_bridge=p_c,
            game_loop_mode=updated.game_loop_mode,
            time_sig=updated.time_sig,
            target_duration_seconds=target_dur,
        )
        updated.sections = [
            compose_section_lego(
                section_id=sid,
                kind=skind,
                label=slabel,
                bars=sbars,
                energy=senergy,
                chord_symbols=schords,
                pack=pack,
                key_root=updated.key_root,
                scale_mode=updated.scale_mode,
                language_mode=updated.language_mode,
                wish_text=updated.wish_text,
                seed_tag=target_preset,
                time_sig=updated.time_sig,
                key_offset_semitones=skey_off,
                tracks_mix=updated.tracks_mix,
            )
            for sid, skind, slabel, sbars, senergy, schords, skey_off in plan
        ]
        updated.form_preset = target_preset
        return updated, {
            "modified": True,
            "action": act,
            "summary": str(
                action_spec.get("summary")
                or f"曲式已扩写为「{target_preset}」（共 {len(updated.sections)} 段 · {updated.total_bars()} 小节 · 约 {updated.duration_seconds():.0f} 秒）"
            ),
            "focus_tab": "structure",
            "highlight_section_id": updated.sections[0].id if updated.sections else "",
            "highlight_track": "",
            "auto_audition": bool(action_spec.get("auto_audition", True)),
        }

    raise ValueError(f"Unsupported director action '{act}'.")
