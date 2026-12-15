"""Unified Clean-Room Instrument & Multi-Piece Drum Kit Catalog (100% MIT).

Single source of truth across:
- Core 1 offline physical/FM/modal/formant DSP synthesizer (`studio_core/audio/offline_synth.py`)
- Browser WebAudio live millisecond synthesizer & mixer (`frontend/web_synth.js`, `frontend/studio.js`)
- SMF Format 1 General MIDI encoder (`studio_core/export/midi_writer.py`)
- Core 2 neural foundation engine prompt tag injection (`studio_core/audio/engine_router.py`)
"""

from __future__ import annotations

from typing import Any

from .models import WishBlueprint

DRUM_LANES: tuple[str, ...] = (
    "kick",
    "snare",
    "chh",
    "ohh",
    "clap",
    "tom",
    "rim",
    "crash",
)

GM_DRUM_NOTE_MAP: dict[str, int] = {
    "kick": 36,   # Bass Drum 1
    "snare": 38,  # Acoustic Snare
    "clap": 39,   # Hand Clap
    "chh": 42,    # Closed Hi-Hat
    "ohh": 46,    # Open Hi-Hat
    "tom": 45,    # Low-Mid Tom
    "rim": 37,    # Side Stick / Rimshot
    "crash": 49,  # Crash Cymbal 1
}

INSTRUMENT_CATALOG: dict[str, list[dict[str, Any]]] = {
    "vocal": [
        {
            "id": "airy_pop",
            "gm_program": 53,
            "label_zh": "空气流行导唱 (Airy Pop)",
            "label_ja": "エアリーポップ (Airy Pop)",
            "label_en": "Airy Pop Vocal",
            "prompt_tag": "airy pop lead vocal, breathy expressive phrasing",
        },
        {
            "id": "warm_rnb",
            "gm_program": 54,
            "label_zh": "丝滑 R&B 灵魂导唱 (Warm R&B)",
            "label_ja": "ウォーム R&B (Warm R&B)",
            "label_en": "Warm R&B Soul Vocal",
            "prompt_tag": "warm R&B neo-soul lead vocal, silky chest resonance",
        },
        {
            "id": "clear_energetic",
            "gm_program": 80,
            "label_zh": "青春摇滚高燃主音 (Energetic Lead)",
            "label_ja": "疾走ロックリード (Energetic Lead)",
            "label_en": "Energetic Rock Lead",
            "prompt_tag": "clear energetic J-Rock lead vocal, bright cutting melody",
        },
        {
            "id": "dreamy_synthpop",
            "gm_program": 85,
            "label_zh": "迷幻合成流行主音 (Dreamy Synth)",
            "label_ja": "ドリーミーシンス (Dreamy Synth)",
            "label_en": "Dreamy Synthpop Lead",
            "prompt_tag": "dreamy synthpop lead vocal, lush chorus synth voice",
        },
        {
            "id": "intimate_folk",
            "gm_program": 73,
            "label_zh": "温暖木笛 / 民谣导唱 (Folk Flute)",
            "label_ja": "フォーク木管フルート (Folk Flute)",
            "label_en": "Intimate Folk & Wooden Flute",
            "prompt_tag": "intimate folk vocal and warm wooden concert flute lead",
        },
        {
            "id": "ethereal_choir",
            "gm_program": 52,
            "label_zh": "空灵圣咏合唱 (Ethereal Choir)",
            "label_ja": "幻想クワイア合唱 (Ethereal Choir)",
            "label_en": "Ethereal Choir Ensemble",
            "prompt_tag": "ethereal choir vocal ensemble, lush cathedral voices",
        },
        {
            "id": "alto_sax_lead",
            "gm_program": 65,
            "label_zh": "午夜萨克斯独奏 (Alto Sax)",
            "label_ja": "ミッドナイト・アルトサックス (Alto Sax)",
            "label_en": "Midnight Alto Saxophone",
            "prompt_tag": "expressive alto saxophone solo lead, smoky jazz reed",
        },
        {
            "id": "violin_solo",
            "gm_program": 40,
            "label_zh": "独奏小提琴 (Solo Violin)",
            "label_ja": "ソロ・ヴァイオリン (Solo Violin)",
            "label_en": "Expressive Solo Violin",
            "prompt_tag": "expressive solo violin lead melody, bowed acoustic string",
        },
        {
            "id": "erhu_lead",
            "gm_program": 110,
            "label_zh": "江南二胡独奏 (Chinese Erhu)",
            "label_ja": "二胡ソロ (Erhu)",
            "label_en": "Traditional Erhu Solo",
            "prompt_tag": "expressive Chinese Erhu bowed two-string solo melody",
        },
        {
            "id": "dizi_bamboo_flute",
            "gm_program": 72,
            "label_zh": "东方竹笛 / 尺八 (Bamboo Dizi)",
            "label_ja": "竹笛・尺八 (Bamboo Flute)",
            "label_en": "Oriental Bamboo Dizi Flute",
            "prompt_tag": "Chinese bamboo dizi flute solo lead, crisp membrane overtone",
        },
        {
            "id": "muted_trumpet_lead",
            "gm_program": 59,
            "label_zh": "爵士弱音小号 (Muted Trumpet)",
            "label_ja": "ミュート・トランペット (Muted Trumpet)",
            "label_en": "Jazz Harmon Muted Trumpet",
            "prompt_tag": "Harmon muted jazz trumpet solo lead, warm smoky brass",
        },
    ],
    "chords": [
        {
            "id": "rhodes_ep",
            "gm_program": 4,
            "label_zh": "昭和 Rhodes 电钢琴 (Rhodes EP)",
            "label_ja": "昭和 Rhodes エレピ (Rhodes EP)",
            "label_en": "1984 Rhodes Electric Piano",
            "prompt_tag": "vintage Rhodes MK1 electric piano chords, warm bell tine",
            "strum": False,
        },
        {
            "id": "electric_piano",
            "gm_program": 5,
            "label_zh": "晶莹 FM 电钢琴 (DX7 Glassy EP)",
            "label_ja": "FM クリスタルエレピ (DX7 EP)",
            "label_en": "FM DX7 Crystalline EP",
            "prompt_tag": "1980s FM DX7 glassy electric piano chords, stereo chorus",
            "strum": False,
        },
        {
            "id": "warm_piano",
            "gm_program": 0,
            "label_zh": "温暖三角钢琴 (Warm Grand Piano)",
            "label_ja": "ウォーム・グランドピアノ (Grand Piano)",
            "label_en": "Warm Acoustic Grand Piano",
            "prompt_tag": "warm acoustic grand piano chords, felt hammer resonance",
            "strum": False,
        },
        {
            "id": "bright_piano_guitar",
            "gm_program": 1,
            "label_zh": "摇滚亮钢琴叠清音吉他 (Piano + Guitar)",
            "label_ja": "ブライトピアノ＆ギター (Piano + Guitar)",
            "label_en": "Bright Rock Piano & Rhythm Guitar",
            "prompt_tag": "bright rock grand piano layered with crisp rhythm electric guitar",
            "strum": True,
        },
        {
            "id": "acoustic_guitar_pad",
            "gm_program": 25,
            "label_zh": "民谣钢弦木吉他扫弦 (Steel Guitar)",
            "label_ja": "アコースティックギター (Steel Guitar)",
            "label_en": "Strummed Steel Acoustic Guitar",
            "prompt_tag": "strummed steel-string acoustic guitar chords",
            "strum": True,
        },
        {
            "id": "clean_jazz_guitar",
            "gm_program": 26,
            "label_zh": "爵士空心清音电吉他 (Clean Jazz Guitar)",
            "label_ja": "クリーン・ジャズギター (Clean Jazz Guitar)",
            "label_en": "Clean Hollow-Body Jazz Guitar",
            "prompt_tag": "clean hollow-body jazz electric guitar chord comping",
            "strum": True,
        },
        {
            "id": "overdrive_rock_guitar",
            "gm_program": 29,
            "label_zh": "青春过载摇滚电吉他 (Overdrive Guitar)",
            "label_ja": "オーバードライブ・ロックギター (OD Guitar)",
            "label_en": "Crunchy Overdriven Rock Guitar",
            "prompt_tag": "crunchy overdriven electric guitar chords, warm tube amp",
            "strum": True,
        },
        {
            "id": "silk_strings",
            "gm_program": 48,
            "label_zh": "交响丝绒弦乐群 (Symphonic Strings)",
            "label_ja": "シンフォニック・ストリングス (Strings)",
            "label_en": "Lush Symphonic Strings",
            "prompt_tag": "lush symphonic bowed string ensemble pad",
            "strum": False,
        },
        {
            "id": "analog_saw_pad",
            "gm_program": 89,
            "label_zh": "复古模拟锯齿垫音 (Analog Saw Pad)",
            "label_ja": "アナログ・ソーパッド (Analog Saw Pad)",
            "label_en": "Vintage Analog Polysynth Pad",
            "prompt_tag": "vintage 1980s analog polysynth saw pad, warm filter sweep",
            "strum": False,
        },
        {
            "id": "hammond_jazz_organ",
            "gm_program": 16,
            "label_zh": "灵魂拉杆旋转风琴 (Hammond B3 Organ)",
            "label_ja": "ハモンド B3 オルガン (Hammond B3)",
            "label_en": "Hammond B3 Rotary Organ",
            "prompt_tag": "soulful Hammond B3 drawbar organ with Leslie rotary speaker",
            "strum": False,
        },
        {
            "id": "synth_brass_80s",
            "gm_program": 62,
            "label_zh": "80s 辉煌合成铜管 (80s Synth Brass)",
            "label_ja": "80s シンセブラス (Synth Brass)",
            "label_en": "1980s Analog Synth Brass",
            "prompt_tag": "1980s analog Oberheim synth brass chord stabs",
            "strum": False,
        },
        {
            "id": "accordion_musette",
            "gm_program": 21,
            "label_zh": "法式街角手风琴 (Musette Accordion)",
            "label_ja": "ミュゼット・アコーディオン (Accordion)",
            "label_en": "French Musette Accordion",
            "prompt_tag": "warm French musette accordion chords, acoustic free-reed",
            "strum": False,
        },
    ],
    "bass": [
        {
            "id": "funky_bass",
            "gm_program": 36,
            "label_zh": "律动击勾电贝斯 (Funky Slap Bass)",
            "label_ja": "ファンキー・スラップベース (Slap Bass)",
            "label_en": "Funky Slap Electric Bass",
            "prompt_tag": "funky slap electric bass groove, crisp thumb pop",
        },
        {
            "id": "driving_pick_bass",
            "gm_program": 34,
            "label_zh": "摇滚拨片电贝斯 (Driving Pick Bass)",
            "label_ja": "ドライビング・ピックベース (Pick Bass)",
            "label_en": "Driving Picked Rock Bass",
            "prompt_tag": "driving picked precision electric bass, tight rock attack",
        },
        {
            "id": "fretless_mwah_bass",
            "gm_program": 35,
            "label_zh": "无品歌唱电贝斯 (Fretless Bass)",
            "label_ja": "フレットレス・ベース (Fretless Bass)",
            "label_en": "Expressive Fretless Bass",
            "prompt_tag": "expressive fretless electric bass, warm mwah sustain",
        },
        {
            "id": "warm_upright_bass",
            "gm_program": 32,
            "label_zh": "原声爵士木贝斯 (Acoustic Upright)",
            "label_ja": "ウッドベース (Acoustic Upright)",
            "label_en": "Warm Plucked Upright Bass",
            "prompt_tag": "warm plucked upright double bass, woody jazz resonance",
        },
        {
            "id": "deep_cello_pulse",
            "gm_program": 42,
            "label_zh": "影视大提琴低音部 (Bowed Cello Bass)",
            "label_ja": "チェロ低音パルス (Bowed Cello)",
            "label_en": "Deep Bowed Cello Pulse",
            "prompt_tag": "deep bowed cello bass pulse, cinematic low strings",
        },
        {
            "id": "rolling_synth_bass",
            "gm_program": 38,
            "label_zh": "复古滚动合成贝斯 (Analog Synth Bass)",
            "label_ja": "アナログ・シンセベース (Synth Bass)",
            "label_en": "Rolling Analog Synth Bass",
            "prompt_tag": "rolling 16th-note analog synth bass, punchy resonant filter",
        },
        {
            "id": "smooth_sub_bass",
            "gm_program": 39,
            "label_zh": "丝滑 R&B 超低音 (Smooth Sub Bass)",
            "label_ja": "スムース・サブベース (Sub Bass)",
            "label_en": "Smooth R&B Sine Sub Bass",
            "prompt_tag": "smooth R&B sine sub bass, warm deep low end",
        },
        {
            "id": "glide_808_bass",
            "gm_program": 39,
            "label_zh": "现代 808 冲击低音 (808 Punch Sub)",
            "label_ja": "808 グライドサブベース (808 Sub)",
            "label_en": "Punchy 808 Glide Bass",
            "prompt_tag": "punchy 808 bass with pitched transient and deep saturated sub",
        },
        {
            "id": "reese_neuro_bass",
            "gm_program": 87,
            "label_zh": "暗涌宽声场合成低音 (Reese Bass)",
            "label_ja": "リース・ベース (Reese Bass)",
            "label_en": "Wide Detuned Reese Bass",
            "prompt_tag": "wide detuned Reese synth bass, dark phasing low movement",
        },
        {
            "id": "acid_303_bass",
            "gm_program": 38,
            "label_zh": "迷幻酸性共振贝斯 (Acid 303 Bass)",
            "label_ja": "アシッド 303 ベース (Acid 303)",
            "label_en": "Squelchy Acid 303 Bass",
            "prompt_tag": "squelchy TB-303 acid bassline, high-resonance filter sweep",
        },
    ],
    "drums": [
        {
            "id": "retro_linn",
            "gm_program": 0,
            "label_zh": "昭和 1984 复古鼓机 (Retro LinnDrum)",
            "label_ja": "昭和 1984 リンドラム (Retro LinnDrum)",
            "label_en": "1984 Retro LinnDrum Kit",
            "prompt_tag": "1980s LinnDrum vintage drum machine groove",
        },
        {
            "id": "gated_80s_drums",
            "gm_program": 0,
            "label_zh": "合成波门限混响大鼓 (80s Gated Kit)",
            "label_ja": "80s ゲートリバーブドラム (Gated Kit)",
            "label_en": "80s Gated Reverb Drum Kit",
            "prompt_tag": "punchy 1980s synthwave drums with gated reverb snare",
        },
        {
            "id": "rnb_pocket",
            "gm_program": 0,
            "label_zh": "丝滑 R&B 口袋律动鼓 (Neo-Soul Pocket)",
            "label_ja": "ネオソウル R&B ドラム (R&B Pocket)",
            "label_en": "Neo-Soul R&B Pocket Kit",
            "prompt_tag": "tight pocket Neo-Soul R&B hip-hop drum kit, crisp rimshot",
        },
        {
            "id": "tight_rock_kit",
            "gm_program": 0,
            "label_zh": "疾走青春原声摇滚鼓 (Tight J-Rock Kit)",
            "label_ja": "タイト・ロックドラム (J-Rock Kit)",
            "label_en": "Tight Acoustic J-Rock Kit",
            "prompt_tag": "energetic live acoustic J-Rock drum kit, crisp snare and crash cymbals",
        },
        {
            "id": "soft_brush_kit",
            "gm_program": 0,
            "label_zh": "温暖民谣爵士刷子鼓 (Soft Brush Kit)",
            "label_ja": "ソフト・ブラシドラム (Brush Kit)",
            "label_en": "Warm Acoustic Brush Drum Kit",
            "prompt_tag": "intimate acoustic brush drum kit and soft wood percussion",
        },
        {
            "id": "cinematic_toms",
            "gm_program": 0,
            "label_zh": "史诗影视战鼓与嗵鼓群 (Cinematic Toms)",
            "label_ja": "シネマティック大太鼓＆タム (Cinematic Toms)",
            "label_en": "Cinematic Taiko & Orchestral Toms",
            "prompt_tag": "epic cinematic taiko drums, deep floor toms, orchestral cymbal swells",
        },
        {
            "id": "tr808_trap_kit",
            "gm_program": 0,
            "label_zh": "现代 TR-808 电子鼓组 (Modern TR-808)",
            "label_ja": "モダン TR-808 キット (Modern 808)",
            "label_en": "Modern TR-808 Electronic Kit",
            "prompt_tag": "crisp TR-808 electronic drum kit, booming 808 kick and sizzle hi-hats",
        },
        {
            "id": "chiptune_arcade_kit",
            "gm_program": 0,
            "label_zh": "红白机 8-Bit 街机噪声鼓 (8-Bit Arcade)",
            "label_ja": "8-Bit アーケードドラム (Chiptune Kit)",
            "label_en": "8-Bit Chiptune Arcade Kit",
            "prompt_tag": "retro 8-bit chiptune arcade noise and triangle percussion",
        },
    ],
    "arp": [
        {
            "id": "brass_bell_arp",
            "gm_program": 14,
            "label_zh": "昭和铜管铃音琶音 (FM Brass Bell)",
            "label_ja": "FM ブラスベル (FM Brass Bell)",
            "label_en": "FM Brass-Bell Arpeggio",
            "prompt_tag": "1980s FM brass-bell arpeggio shimmer",
        },
        {
            "id": "celesta_harp_arp",
            "gm_program": 8,
            "label_zh": "星辉钢片琴与竖琴 (Celesta & Harp)",
            "label_ja": "チェレスタ＆ハープ (Celesta & Harp)",
            "label_en": "Celesta & Concert Harp",
            "prompt_tag": "magical celesta chime and concert harp arpeggio",
        },
        {
            "id": "sparkle_bell_arp",
            "gm_program": 11,
            "label_zh": "晶莹爵士颤音琴 (Vibraphone)",
            "label_ja": "ヴィブラフォン (Vibraphone)",
            "label_en": "Sparkling Jazz Vibraphone",
            "prompt_tag": "sparkling vibraphone mallet arpeggio with warm tremolo",
        },
        {
            "id": "cyber_pulse_arp",
            "gm_program": 81,
            "label_zh": "赛博脉冲方波琶音 (Cyber Pulse)",
            "label_ja": "サイバーパルス (Cyber Pulse)",
            "label_en": "Cyberpunk PWM Pulse Arp",
            "prompt_tag": "cyberpunk pulse-width synth arpeggio",
        },
        {
            "id": "supersaw_trance_arp",
            "gm_program": 81,
            "label_zh": "宽声场青春超锯齿琶音 (Supersaw Pluck)",
            "label_ja": "スーパーソー・プラック (Supersaw)",
            "label_en": "Wide Stereo Supersaw Pluck",
            "prompt_tag": "euphoric wide stereo supersaw synth pluck arpeggio",
        },
        {
            "id": "fingerstyle_pluck",
            "gm_program": 24,
            "label_zh": "温暖尼龙弦指弹吉他 (Nylon Fingerstyle)",
            "label_ja": "ナイロン弦指弾きギター (Nylon Pluck)",
            "label_en": "Nylon Fingerstyle Guitar",
            "prompt_tag": "intimate nylon-string fingerstyle acoustic guitar arpeggio",
        },
        {
            "id": "silk_pluck",
            "gm_program": 107,
            "label_zh": "东方古筝清越泛音 (Chinese Guzheng)",
            "label_ja": "中国古箏プラック (Guzheng)",
            "label_en": "Chinese Guzheng Plucked Zither",
            "prompt_tag": "Chinese Guzheng plucked zither arpeggio, fingernail attack and micro-bend",
        },
        {
            "id": "pipa_jade_pluck",
            "gm_program": 105,
            "label_zh": "珠落玉盘琵琶点拨 (Chinese Pipa)",
            "label_ja": "琵琶プラック (Chinese Pipa)",
            "label_en": "Chinese Pipa Plucked Lute",
            "prompt_tag": "traditional Chinese Pipa plucked lute arpeggio, crisp pear-wood resonance",
        },
        {
            "id": "koto_sakura_pluck",
            "gm_program": 107,
            "label_zh": "和风十三弦筝 (Japanese Koto)",
            "label_ja": "十三絃箏 (Japanese Koto)",
            "label_en": "Japanese 13-String Koto",
            "prompt_tag": "Japanese 13-string Koto pluck arpeggio, taut silk string",
        },
        {
            "id": "kalimba_thumb_arp",
            "gm_program": 108,
            "label_zh": "治愈拇指琴 / 八音盒 (Kalimba & Music Box)",
            "label_ja": "カリンバ＆オルゴール (Kalimba)",
            "label_en": "Kalimba Thumb Piano & Music Box",
            "prompt_tag": "warm wooden Kalimba thumb piano and delicate music box chime",
        },
        {
            "id": "marimba_wood_arp",
            "gm_program": 12,
            "label_zh": "玫瑰木马林巴木琴 (Rosewood Marimba)",
            "label_ja": "ローズウッド・マリンバ (Marimba)",
            "label_en": "Warm Rosewood Marimba",
            "prompt_tag": "warm rosewood marimba mallet arpeggio",
        },
        {
            "id": "pizzicato_strings_arp",
            "gm_program": 45,
            "label_zh": "室内乐俏皮弦乐拨奏 (Pizzicato Strings)",
            "label_ja": "ピッツィカート弦楽 (Pizzicato)",
            "label_en": "Chamber Pizzicato Strings",
            "prompt_tag": "orchestral chamber pizzicato plucked strings",
        },
        {
            "id": "chiptune_8bit_arp",
            "gm_program": 80,
            "label_zh": "复古红白机 8-Bit 芯片琶音 (8-Bit Chiptune)",
            "label_ja": "8-Bit チップチューン (8-Bit Arp)",
            "label_en": "Retro 8-Bit Chiptune Pulse",
            "prompt_tag": "retro 8-bit NES chiptune pulse wave arpeggio",
        },
    ],
}

GM_PROGRAM_BY_INSTRUMENT: dict[str, int] = {
    entry["id"]: int(entry["gm_program"])
    for track_name, entries in INSTRUMENT_CATALOG.items()
    if track_name != "drums"
    for entry in entries
}

PROMPT_TAG_BY_INSTRUMENT: dict[str, str] = {
    entry["id"]: str(entry["prompt_tag"])
    for entries in INSTRUMENT_CATALOG.values()
    for entry in entries
}

STRUMMED_CHORD_INSTRUMENTS: frozenset[str] = frozenset(
    entry["id"]
    for entry in INSTRUMENT_CATALOG["chords"]
    if entry.get("strum")
)

DRUM_KIT_IDS: frozenset[str] = frozenset(entry["id"] for entry in INSTRUMENT_CATALOG["drums"])
BASS_INSTRUMENT_IDS: frozenset[str] = frozenset(entry["id"] for entry in INSTRUMENT_CATALOG["bass"])
CHORD_INSTRUMENT_IDS: frozenset[str] = frozenset(entry["id"] for entry in INSTRUMENT_CATALOG["chords"])
LEAD_INSTRUMENT_IDS: frozenset[str] = frozenset(entry["id"] for entry in INSTRUMENT_CATALOG["vocal"])
ARP_INSTRUMENT_IDS: frozenset[str] = frozenset(entry["id"] for entry in INSTRUMENT_CATALOG["arp"])

ALL_INSTRUMENTS_FLAT: list[dict[str, Any]] = [
    {**entry, "group": group_name}
    for group_name, entries in INSTRUMENT_CATALOG.items()
    for entry in entries
]

# Intelligent 9..11 track starting orchestra/band presets per genre pack (expandable up to 24 tracks)
GENRE_EXTRA_ENSEMBLE_TRACKS: dict[str, list[dict[str, Any]]] = {
    "citypop_1984": [
        {"name": "harmony", "role": "harmony", "label": "和声伴唱 (Harmony)", "instrument": "dreamy_synthpop", "gain_db": -5.0, "pan": -0.25, "reverb_send": 0.36, "sidechain_duck": 0.12},
        {"name": "lead_solo", "role": "lead_solo", "label": "萨克斯独奏/呼应 (Sax Solo)", "instrument": "alto_sax_lead", "gain_db": -1.8, "pan": 0.16, "reverb_send": 0.34, "sidechain_duck": 0.10},
        {"name": "rhythm", "role": "rhythm", "label": "清音爵士吉他 (Clean Guitar)", "instrument": "clean_jazz_guitar", "gain_db": -3.8, "pan": 0.32, "reverb_send": 0.24, "sidechain_duck": 0.24},
        {"name": "strings_pad", "role": "pad", "label": "80s 辉煌铜管铺底 (Brass & Pad)", "instrument": "synth_brass_80s", "gain_db": -4.6, "pan": -0.28, "reverb_send": 0.42, "sidechain_duck": 0.32},
    ],
    "jrock_shinkai_sprint": [
        {"name": "harmony", "role": "harmony", "label": "副歌高音和声 (Harmony)", "instrument": "airy_pop", "gain_db": -4.8, "pan": -0.22, "reverb_send": 0.30, "sidechain_duck": 0.08},
        {"name": "lead_solo", "role": "lead_solo", "label": "独奏小提琴/华彩 (Solo Lead)", "instrument": "violin_solo", "gain_db": -1.6, "pan": 0.18, "reverb_send": 0.32, "sidechain_duck": 0.10},
        {"name": "rhythm", "role": "rhythm", "label": "过载摇滚电吉他 (OD Guitar)", "instrument": "overdrive_rock_guitar", "gain_db": -2.4, "pan": 0.38, "reverb_send": 0.18, "sidechain_duck": 0.20},
        {"name": "strings_pad", "role": "pad", "label": "交响弦乐推进 (Strings)", "instrument": "silk_strings", "gain_db": -4.2, "pan": -0.34, "reverb_send": 0.40, "sidechain_duck": 0.26},
        {"name": "perc_fx", "role": "perc", "label": "战鼓与吊镲冲击 (Impact Perc)", "instrument": "cinematic_toms", "gain_db": -3.5, "pan": 0.08, "reverb_send": 0.24, "sidechain_duck": 0.0},
    ],
    "oriental_pentatonic_rnb": [
        {"name": "harmony", "role": "harmony", "label": "气声三度和声 (Silk Harmony)", "instrument": "airy_pop", "gain_db": -5.2, "pan": -0.24, "reverb_send": 0.38, "sidechain_duck": 0.12},
        {"name": "lead_solo", "role": "lead_solo", "label": "江南二胡呼应/独奏 (Erhu Solo)", "instrument": "erhu_lead", "gain_db": -2.0, "pan": 0.18, "reverb_send": 0.38, "sidechain_duck": 0.10},
        {"name": "rhythm", "role": "rhythm", "label": "琵琶点拨副织体 (Pipa Rhythm)", "instrument": "pipa_jade_pluck", "gain_db": -3.8, "pan": -0.32, "reverb_send": 0.30, "sidechain_duck": 0.18},
        {"name": "strings_pad", "role": "pad", "label": "烟雨丝弦长音 (Silk Strings)", "instrument": "silk_strings", "gain_db": -4.8, "pan": 0.30, "reverb_send": 0.44, "sidechain_duck": 0.28},
        {"name": "perc_fx", "role": "perc", "label": "竹木敲边与刷子鼓 (Wood Perc)", "instrument": "soft_brush_kit", "gain_db": -4.5, "pan": -0.14, "reverb_send": 0.20, "sidechain_duck": 0.0},
    ],
    "indie_folk_ballad": [
        {"name": "harmony", "role": "harmony", "label": "温暖气声合唱 (Warm Harmony)", "instrument": "ethereal_choir", "gain_db": -5.5, "pan": -0.22, "reverb_send": 0.40, "sidechain_duck": 0.10},
        {"name": "lead_solo", "role": "lead_solo", "label": "东方竹笛/木笛间奏 (Flute Solo)", "instrument": "dizi_bamboo_flute", "gain_db": -2.2, "pan": 0.15, "reverb_send": 0.36, "sidechain_duck": 0.08},
        {"name": "rhythm", "role": "rhythm", "label": "晚风立式钢琴 (Warm Piano)", "instrument": "warm_piano", "gain_db": -3.5, "pan": 0.28, "reverb_send": 0.32, "sidechain_duck": 0.16},
        {"name": "strings_pad", "role": "pad", "label": "街角手风琴暖垫 (Accordion Pad)", "instrument": "accordion_musette", "gain_db": -5.0, "pan": -0.30, "reverb_send": 0.38, "sidechain_duck": 0.20},
    ],
    "cyber_synthwave_drive": [
        {"name": "harmony", "role": "harmony", "label": "声码器合唱和音 (Vocoder Choir)", "instrument": "ethereal_choir", "gain_db": -5.0, "pan": -0.26, "reverb_send": 0.42, "sidechain_duck": 0.25},
        {"name": "lead_solo", "role": "lead_solo", "label": "霓虹脉冲主奏 (Analog Solo)", "instrument": "clear_energetic", "gain_db": -1.8, "pan": 0.14, "reverb_send": 0.34, "sidechain_duck": 0.18},
        {"name": "rhythm", "role": "rhythm", "label": "晶莹 DX7 FM 电钢 (DX7 Comp)", "instrument": "electric_piano", "gain_db": -3.6, "pan": 0.32, "reverb_send": 0.28, "sidechain_duck": 0.30},
        {"name": "strings_pad", "role": "pad", "label": "80s 辉煌合成铜管 (Synth Brass)", "instrument": "synth_brass_80s", "gain_db": -4.0, "pan": -0.32, "reverb_send": 0.40, "sidechain_duck": 0.35},
    ],
    "fantasy_game_suite": [
        {"name": "harmony", "role": "harmony", "label": "木管齐奏和声 (Woodwind Choir)", "instrument": "intimate_folk", "gain_db": -4.6, "pan": -0.24, "reverb_send": 0.42, "sidechain_duck": 0.12},
        {"name": "lead_solo", "role": "lead_solo", "label": "首席小提琴独奏 (1st Violin Solo)", "instrument": "violin_solo", "gain_db": -1.5, "pan": 0.16, "reverb_send": 0.38, "sidechain_duck": 0.10},
        {"name": "rhythm", "role": "rhythm", "label": "室内乐弦乐拨奏 (Pizzicato)", "instrument": "pizzicato_strings_arp", "gain_db": -3.6, "pan": 0.32, "reverb_send": 0.28, "sidechain_duck": 0.15},
        {"name": "strings_pad", "role": "pad", "label": "史诗圆号与铜管群 (Epic Brass)", "instrument": "synth_brass_80s", "gain_db": -3.8, "pan": -0.34, "reverb_send": 0.45, "sidechain_duck": 0.22},
        {"name": "perc_fx", "role": "perc", "label": "高频金属与镲片层 (Cymbal Swell)", "instrument": "soft_brush_kit", "gain_db": -4.4, "pan": 0.12, "reverb_send": 0.32, "sidechain_duck": 0.0},
        {"name": "sub_layer", "role": "bass", "label": "深渊超低频底盘 (Sub Foundation)", "instrument": "smooth_sub_bass", "gain_db": -4.2, "pan": 0.0, "reverb_send": 0.04, "sidechain_duck": 0.30},
    ],
}

FORM_PRESETS_CATALOG: list[dict[str, Any]] = [
    {
        "id": "sketch_45s",
        "label_zh": "灵感速写 (约 45~55秒 · 4段)",
        "label_ja": "クイックスケッチ (約50秒・4段)",
        "label_en": "Quick Sketch (~50s · 4 Sections)",
        "approx_seconds": 50,
    },
    {
        "id": "standard_3m15s",
        "label_zh": "标准商业单曲 (约 3分15秒 · 11段全编制)",
        "label_ja": "標準フルシングル (約3分15秒・11段)",
        "label_en": "Full Radio Single (~3m15s · 11 Sections)",
        "approx_seconds": 195,
    },
    {
        "id": "epic_5m30s",
        "label_zh": "史诗叙事长曲 (约 5分~6分钟 · 双Solo升调大歌)",
        "label_ja": "叙事詩ロング曲 (約5分半・ダブルソロ転調)",
        "label_en": "Epic Narrative Long-Form (~5m30s · Dual Solo & Key Lift)",
        "approx_seconds": 330,
    },
    {
        "id": "game_loop_64b",
        "label_zh": "游戏多阶段循环 (64小节 · 探索→潜行→危机→战斗)",
        "label_ja": "ゲーム4段階シームレスループ (64小節)",
        "label_en": "Game 4-Stage Seamless Loop (64 Bars)",
        "approx_seconds": 125,
    },
]


def get_instrument_catalog_payload() -> dict[str, Any]:
    total_patches = sum(len(v) for v in INSTRUMENT_CATALOG.values())
    return {
        "total_patches": total_patches,
        "max_dynamic_tracks": 24,
        "drum_lanes": list(DRUM_LANES),
        "form_presets": FORM_PRESETS_CATALOG,
        "tracks": INSTRUMENT_CATALOG,
        "all_instruments": ALL_INSTRUMENTS_FLAT,
    }


def build_dynamic_instrumentation_prompt(blueprint: WishBlueprint) -> str:
    """Combines base genre tags with active mixer track instruments so Core 2 (ACE-Step 1.5) honors track swaps."""
    base = (blueprint.prompt_tags_export or "").strip()
    specs = blueprint.tracks_mix or []
    any_solo = any(bool(t.solo) for t in specs)
    base_low = base.lower()

    active_tags: list[str] = []
    for tr in specs:
        audible = bool(tr.solo) if any_solo else (not bool(tr.mute))
        if not audible:
            continue
        if tr.name == "vocal" and blueprint.vocal_gender == "instrumental":
            # In instrumental mode, a non-muted lead instrument acts as an instrumental solo lead
            pass
        tag = PROMPT_TAG_BY_INSTRUMENT.get(tr.instrument, "").strip()
        if tag and tag.lower() not in base_low and tag not in active_tags:
            active_tags.append(tag)

    if not active_tags:
        return base
    joined = ", ".join(active_tags)
    return f"{base}; active instrumentation: {joined}" if base else joined
