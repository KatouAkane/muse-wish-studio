"""Deterministic instrument recognition and lyric phrase placement for natural-language wishes."""

from __future__ import annotations

import math
import re
from typing import Any

from .instrument_catalog import ALL_INSTRUMENTS_FLAT
from .lyric_style_linter import lint_lyrics_lines
from .models import MAX_DYNAMIC_TRACKS, SectionSpec, TrackMixSpec, quarter_beats_per_bar, strong_beats
from .prosody_guard import ZH_TONE_HEIGHT, snap_pitch_to_scale, tokenize_multilingual_line

# In addition to catalogue IDs and translated names, support common abbreviated names.
_ALIASES = {
    "airy_pop": "气声导唱|空气流行|airy pop",
    "warm_rnb": "灵魂导唱|丝滑人声|soul vocal",
    "clear_energetic": "摇滚主音|高燃主音|rock lead",
    "dreamy_synthpop": "合成流行主音|dreamy synth",
    "intimate_folk": "木笛|民谣导唱|folk flute",
    "ethereal_choir": "圣咏|唱诗班|合唱团|choir|コーラス",
    "alto_sax_lead": "萨克斯|萨克斯风|薩克斯|sax|saxophone|サックス",
    "violin_solo": "小提琴|violin|バイオリン|ヴァイオリン",
    "erhu_lead": "二胡|erhu",
    "dizi_bamboo_flute": "竹笛|笛子|尺八|dizi|bamboo flute|flute",
    "muted_trumpet_lead": "弱音小号|小号|trumpet|トランペット",
    "rhodes_ep": "罗德电钢|rhodes|ローズ",
    "electric_piano": "电钢琴|电钢|electric piano|dx7|エレピ",
    "warm_piano": "钢琴|三角钢琴|鋼琴|piano|ピアノ",
    "bright_piano_guitar": "亮钢琴叠清音吉他|钢琴叠吉他|piano + guitar",
    "acoustic_guitar_pad": "木吉他|民谣吉他|吉他|acoustic guitar|guitar|アコギ",
    "clean_jazz_guitar": "电吉他|爵士吉他|清音吉他|jazz guitar|electric guitar|エレキギター",
    "overdrive_rock_guitar": "过载吉他|失真吉他|摇滚电吉他|overdrive guitar|distorted guitar",
    "silk_strings": "弦乐|弦楽|交响弦乐群|strings|string section",
    "analog_saw_pad": "模拟垫音|锯齿垫音|saw pad",
    "hammond_jazz_organ": "哈蒙德|拉杆风琴|管风琴|hammond|organ|オルガン",
    "synth_brass_80s": "铜管|brass|ブラス",
    "accordion_musette": "手风琴|手風琴|accordion|アコーディオン",
    "funky_bass": "击勾贝斯|贝斯|贝司|slap bass|bass|ベース",
    "driving_pick_bass": "拨片贝斯|拨片电贝斯|pick bass",
    "fretless_mwah_bass": "无品贝斯|无品电贝斯|fretless",
    "warm_upright_bass": "木贝斯|低音提琴|倍大提琴|upright bass|double bass",
    "deep_cello_pulse": "大提琴|cello|チェロ",
    "rolling_synth_bass": "合成贝斯|synth bass",
    "smooth_sub_bass": "超低音|sub bass|subbass",
    "glide_808_bass": "808|808 bass|808贝斯|滑音低音",
    "reese_neuro_bass": "里斯贝斯|reese bass|reese",
    "acid_303_bass": "303|tb-303|酸性贝斯|acid bass",
    "retro_linn": "复古鼓机|linn drum|linndrum",
    "gated_80s_drums": "门限混响鼓|门限鼓|gated drums",
    "rnb_pocket": "口袋鼓|口袋律动鼓|pocket drums",
    "tight_rock_kit": "摇滚鼓|架子鼓|rock drums|drum kit",
    "soft_brush_kit": "刷子鼓|爵士刷鼓|brush kit|brushes",
    "cinematic_toms": "战鼓|嗵鼓|桶鼓|toms",
    "tr808_trap_kit": "808鼓机|808鼓|tr808|tr-808|808 drums|trap drums",
    "chiptune_arcade_kit": "街机鼓|噪声鼓|8-bit drums",
    "brass_bell_arp": "铜管铃音|brass bell",
    "celesta_harp_arp": "钢片琴|竖琴|harp|celesta|ハープ",
    "sparkle_bell_arp": "颤音琴|vibraphone|vibes",
    "cyber_pulse_arp": "脉冲方波|pulse arp",
    "supersaw_trance_arp": "超锯齿|supersaw",
    "fingerstyle_pluck": "指弹吉他|指弹|尼龙吉他|fingerstyle guitar|fingerstyle|nylon guitar",
    "silk_pluck": "古筝|古箏|guzheng",
    "pipa_jade_pluck": "琵琶|pipa",
    "koto_sakura_pluck": "日本筝|十三弦筝|和筝|箏|koto",
    "kalimba_thumb_arp": "拇指琴|八音盒|卡林巴|kalimba|music box",
    "marimba_wood_arp": "马林巴|木琴|marimba|マリンバ",
    "pizzicato_strings_arp": "弦乐拨奏|弦乐拨弦|pizzicato",
    "chiptune_8bit_arp": "芯片琶音|8-bit arp|chip arpeggio",
}


def _alias_table() -> dict[str, dict[str, Any]]:
    aliases = {}
    for item in ALL_INSTRUMENTS_FLAT:
        key = item["id"]
        labels = [item[f"label_{lang}"].split(" (")[0] for lang in ("zh", "ja", "en")]
        for token in [*_ALIASES.get(key, "").split("|"), key, key.replace("_", " "), *labels]:
            if token:
                aliases[token.casefold()] = item
    return aliases


_LOOKUP = _alias_table()
_NAMES = re.compile("|".join(
    (r"(?<![a-z0-9_])" if key[0].isascii() else "") + re.escape(key)
    + (r"(?![a-z0-9_])" if key[-1].isascii() else "")
    for key in sorted(_LOOKUP, key=len, reverse=True)
))


def orchestrate_wish(wish: str, tracks: list[TrackMixSpec]) -> list[str]:
    """Attach requested voices once, resolving longer names before embedded ones."""
    groups = {"vocal": "lead_solo", "chords": "rhythm", "arp": "arp", "bass": "bass", "drums": "perc"}
    text = wish.casefold()
    named = []
    existing = {track.instrument for track in tracks}
    for match in _NAMES.finditer(text):
        if re.search(r"(?:不要|不加|不用|去掉|去除|无|ない|without\b|no\b)\s*$", text[:match.start()]):
            continue
        item = _LOOKUP[match[0]]
        key = item["id"]
        if key not in named:
            named.append(key)
        if key in existing or len(tracks) >= MAX_DYNAMIC_TRACKS:
            continue
        tracks.append(TrackMixSpec(
            name=f"wish_{key}", instrument=key, label=item["label_zh"],
            role=groups[item["group"]], gain_db=-4.0,
            pan=0 if item["group"] == "bass" else (-0.18 if len(tracks) % 2 else 0.18),
            reverb_send=0.08 if item["group"] == "bass" else 0.24,
        ))
        existing.add(key)
    return named


_HEADERS = {
    "主歌": "verse", "副歌": "chorus", "导歌": "prechorus", "预副歌": "prechorus",
    "桥段": "bridge", "前奏": "intro", "间奏": "interlude", "尾奏": "outro", "终极副歌": "finalchorus",
}


def assign_lyrics(draft: str, form: list[tuple]) -> dict[str, list[str]] | None:
    """Route exact section IDs or sequential Verse/Chorus headings, preserving all user lines."""
    if not draft.strip():
        return None
    if len(draft) > 16000:
        raise ValueError("歌词超过 16000 字符")
    result = {row[0]: [] for row in form}
    unmarked = []
    target = None
    used = set()
    for line in map(str.strip, draft.splitlines()):
        if not line:
            continue
        header = re.fullmatch(r"[\[【](.+?)[\]】]", line)
        if header:
            name = re.sub(r"[_\s-]", "", header[1].casefold())
            name = re.sub(r"^[一-鿿]+", lambda m: _HEADERS.get(m[0], m[0]), name)
            candidates = [sid for sid in result if sid.replace("_", "").casefold() == name]
            if not candidates:
                candidates = [sid for sid, kind, *_ in form if kind.casefold() == name and sid not in used]
            if not candidates:
                raise ValueError(f"当前曲式找不到歌词段落 {line}")
            target = candidates[0]
            used.add(target)
        elif target is None:
            unmarked.append(line)
        else:
            result[target].append(line)
    if unmarked:
        available = [row for row in form if row[1] in ("Verse", "Chorus", "PreChorus", "Bridge") and row[0] not in used]
        if not available:
            raise ValueError("请为开头的歌词指定段落")
        # Distribute unlabelled phrases in order, weighted by the number of bars.
        bars = sum(row[3] for row in available)
        consumed = accumulated = 0
        for sid, _, _, count, *_ in available:
            accumulated += count
            end = math.ceil(len(unmarked) * accumulated / bars)
            result[sid] = unmarked[consumed:end]
            consumed = end
    lines = [line for phrase in result.values() for line in phrase]
    if not lines:
        raise ValueError("歌词草稿只有段落标题")
    if lint_lyrics_lines(lines)["p0_count"]:
        raise ValueError("歌词草稿命中套话禁词，请改写后再试")
    return result


def _phrase_onsets(group, start: float, limit: float, beats: int, accents: tuple[float, ...]):
    """Quantize a sung phrase to sixteenths while reserving the final half beat for breathing."""
    count = len(group)
    grid_start, grid_end = math.ceil(start * 4), math.floor(limit * 4)
    if grid_end - grid_start < count:
        raise ValueError("该段歌词过密，请拆句或选用更长曲式")
    # Give a Japanese geminate half the time of a normal mora, keeping long vowels on separate notes.
    weights = [0.5 if tok.lang == "ja" and tok.text in ("っ", "ッ") else 1 for tok in group]
    span = min(grid_end - grid_start, 6 * count)
    unit = span / sum(weights)
    ideal = grid_start
    if not any(tok.lang == "en" for tok in group):
        positions = []
        for index, weight in enumerate(weights):
            lower = positions[-1] + 1 if positions else grid_start
            positions.append(max(lower, min(round(ideal), grid_end - count + index)))
            ideal += unit * weight
        return [pos / 4 for pos in positions]
    # Dynamic programming keeps the whole phrase in view. Reserving space for the
    # next stress avoids pushing the final word out of the last available accent.
    states = {grid_start - 1: 0.0}
    parents = []
    for index, tok in enumerate(group):
        primary = tok.lang == "en" and tok.tone_or_stress == 2
        following, previous = {}, {}
        left, right = grid_start + index, grid_end - (count - index)
        center = max(left, min(right, round(ideal)))
        lower, upper = max(left, center - 8), min(right, center + 8)
        for step in {left, *range(lower, upper + 1)}:
            best = min(((cost, pos) for pos, cost in states.items() if pos < step), default=None)
            if best is None:
                continue
            cost, parent = best
            if primary:
                cost += 0 if (step / 4) % beats in accents else 1 if step % 4 == 2 else 24
            following[step] = cost + abs(step - ideal)
            previous[step] = parent
        states = following
        parents.append(previous)
        ideal += unit * weights[index]
    step = min(states, key=states.get)
    positions = []
    for previous in reversed(parents):
        positions.append(step / 4)
        step = previous[step]
    return positions[::-1]


def fit_lyric_melody(
    sec: SectionSpec, language: str, key_root: str, scale: str, time_sig: str,
) -> None:
    """Build one real lead note per syllable, borrowing contour from the composed motif."""
    beats = quarter_beats_per_bar(time_sig)
    accents = strong_beats(time_sig)
    phrase_span = sec.bars * beats / len(sec.lyrics_lines)
    melody = []
    for line_index, line in enumerate(sec.lyrics_lines):
        group = tokenize_multilingual_line(line, language_hint=language.split("_")[0])
        if not group:
            raise ValueError(f"第 {line_index + 1} 句没有可对齐的音节")
        start = line_index * phrase_span
        limit = start + phrase_span - 0.5
        positions = _phrase_onsets(group, start, limit, beats, accents)
        # Preserve the hook's pickup pattern after fitting a new syllable count.
        if sec.kind=="Chorus" and len(group)>=5 and all(t.lang=="zh" for t in group):
            prefix = [start,start+.5,start+1,start+1.5]
            if positions[4]>=prefix[-1]+.25:
                positions[:4]=prefix
        for i, (tok, pos) in enumerate(zip(group, positions)):
            nearest = min(sec.melody_notes, key=lambda n: abs(n["beat"] - pos))
            pitch = snap_pitch_to_scale(nearest["pitch"], key_root, scale)
            if i and tok.lang == group[i - 1].lang == "zh":
                dt = ZH_TONE_HEIGHT[tok.tone_or_stress] - ZH_TONE_HEIGHT[group[i - 1].tone_or_stress]
                previous = melody[-1]["pitch"]
                if abs(dt) >= 1.5 and (pitch - previous) * dt < 0 and abs(pitch - previous) >= 3:
                    pitch = previous
            if sec.kind=="Chorus" and line_index%2==1 and i==1 and tok.lang==group[0].lang=="zh":
                # Approach the apex from a chord tone. A low third tone must not leap upward.
                if dt > -1.5:
                    origin = melody[-1]["pitch"]
                    for step in (7,9,8):
                        if origin+step<=81 and snap_pitch_to_scale(origin+step,key_root,scale)==origin+step:
                            pitch=origin+step
                            break
            stressed = tok.lang == "en" and tok.tone_or_stress == 2
            if stressed and i and group[i - 1].tone_or_stress != 2:
                pitch = max(pitch, snap_pitch_to_scale(melody[-1]["pitch"] + 1, key_root, scale))
            space = positions[i + 1] - pos if i + 1 < len(positions) else limit - pos
            duration = min(1.5, space * (1 if stressed else 0.92))
            if tok.lang == "ja" and tok.text in ("っ", "ッ"):
                duration = min(duration, 0.35)
            melody.append({
                "beat": pos,
                "duration": round(duration, 3),
                "pitch": min(84, pitch),
                "velocity": min(122, nearest["velocity"] + (10 if stressed else 0)),
            })
    sec.melody_notes = melody
