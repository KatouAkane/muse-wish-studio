"""Trilingual & Mixed-Language Lyric-Melody Prosody Guard (zh / ja / en).

0-Token deterministic linguistic-musical alignment engine:
1. Chinese (`zh`): 4-tone extraction (`pypinyin` with offline fallback) + 3rd-tone sandhi (`3+3 -> 2+3`),
   anti-inversion contour verification (`Delta Tone` vs `Delta MIDI Pitch`), and 13-Zhe rhyme candidates.
2. Japanese (`ja`): Exact Mora (モーラ) segmentation — merges palatalized digraphs (`きゃ/しゅ/ちょ/ファ`)
   into 1 Mora, keeps geminate `っ` (staccato half-beat), moraic nasal `ん`, and long vowel `ー` as independent Morae,
   with built-in lyric kanji-to-kana reading lexicon.
3. English (`en`): Multi-syllable vowel-cluster segmentation + lexical stress estimation (`0` unstressed function word,
   `1` secondary/unstressed syllable, `2` primary stressed syllable) aligned to strong metric beats.
"""

from __future__ import annotations

import re
from typing import Any

from .models import LyricToken, SectionSpec, quarter_beats_per_bar, strong_beats

try:
    from pypinyin import Style, pinyin as _pypinyin_fn
except Exception:  # pragma: no cover - graceful fallback if pypinyin not yet loaded
    _pypinyin_fn = None
    Style = None


# Built-in fallback tone map for common lyric characters & test cases
FALLBACK_ZH_PINYIN: dict[str, tuple[str, int]] = {
    "买": ("mai", 3), "马": ("ma", 3), "埋": ("mai", 2), "骂": ("ma", 4),
    "便": ("bian", 4), "利": ("li", 4), "店": ("dian", 4), "冰": ("bing", 1),
    "块": ("kuai", 4), "撞": ("zhuang", 4), "响": ("xiang", 3), "塑": ("su", 4),
    "料": ("liao", 4), "杯": ("bei", 1), "沿": ("yan", 2), "末": ("mo", 4),
    "班": ("ban", 1), "电": ("dian", 4), "车": ("che", 1), "正": ("zheng", 4),
    "拐": ("guai", 3), "过": ("guo", 4), "旧": ("jiu", 4), "海": ("hai", 3),
    "岸": ("an", 4), "线": ("xian", 4), "风": ("feng", 1), "吹": ("chui", 1),
    "晚": ("wan", 3), "夏": ("xia", 4), "夜": ("ye", 4), "光": ("guang", 1),
    "温": ("wen", 1), "柔": ("rou", 2), "走": ("zou", 3), "手": ("shou", 3),
}

# Tone height target model (Chao's 5-level pitch scale normalized around 0)
ZH_TONE_HEIGHT: dict[int, float] = {
    1: 2.0,    # 55 High level
    2: 0.9,    # 35 Rising
    3: -1.8,   # 214 Low dipping
    4: -0.9,   # 51 Falling (starts high, drops)
    0: 0.0,    # Neutral
}

# Rhyme candidate bank by Chinese vowel group
ZH_RHYME_CANDIDATES: dict[str, list[str]] = {
    "an": ["岸", "晚", "弯", "蓝", "慢", "散"],
    "ang": ["光", "窗", "响", "长", "方", "凉"],
    "ou": ["手", "走", "口", "扣", "头", "秋"],
    "ao": ["潮", "笑", "角", "号", "梢", "早"],
    "i": ["里", "起", "雨", "漆", "底", "意"],
    "u": ["路", "雾", "步", "度", "处", "暮"],
    "ai": ["海", "开", "台", "来", "白", "外"],
    "ei": ["杯", "水", "吹", "灰", "尾", "北"],
}

# Japanese common song kanji -> kana reading lexicon for accurate Mora counting
JA_KANJI_LEXICON: list[tuple[str, str]] = [
    ("終電", "しゅうでん"), ("街灯り", "まちあかり"), ("潮風", "しおかぜ"),
    ("約束", "やくそく"), ("改札", "かいさつ"), ("向こう", "むこう"),
    ("真夜中", "まよなか"), ("言いかけた", "いいかけた"), ("言葉", "ことば"),
    ("預けたら", "あずけたら"), ("夜明け前", "よあけまえ"), ("放課後", "ほうかご"),
    ("坂道", "さかみち"), ("踏み込んで", "ふみこんで"), ("入道雲", "にゅうどうぐも"),
    ("追い越して", "おいこして"), ("踏み切り", "ふみきり"), ("自転車", "じてんしゃ"),
    ("夏空", "なつぞら"), ("地平線", "ちへいせん"), ("石畳", "いしだたみ"),
    ("通り雨", "とおりあめ"), ("軒先", "のきさき"), ("茶碗", "ちゃわん"),
    ("湯気", "ゆげ"), ("手紙", "てがみ"), ("川舟", "かわぶね"),
    ("白壁", "しらかべ"), ("木窓", "きまど"), ("季節", "きせつ"),
    ("茶葉", "ちゃば"), ("魔法瓶", "まほうびん"), ("白湯", "さゆ"),
    ("白線", "はくせん"), ("内側", "うちがわ"), ("袖口", "そでぐち"),
    ("毛玉", "けだま"), ("北風", "きたかぜ"), ("時刻表", "じこくひょう"),
    ("落ち葉", "おちば"), ("列車", "れっしゃ"), ("時計", "とけい"),
    ("窓", "まど"), ("揺れる", "ゆれる"), ("指", "ゆび"), ("弾いた", "はじいた"),
    ("夏", "なつ"), ("手", "て"), ("振った", "ふった"), ("光る", "ひかる"),
    ("歌", "うた"), ("今", "いま"), ("回り出す", "まわりだす"), ("波", "なみ"),
    ("空", "そら"), ("少し", "すこし"), ("青くなる", "あおくなる"), ("影", "かげ"),
    ("粉", "こな"), ("残る", "のこる"), ("袖", "そで"), ("開く", "ひらく"),
    ("音", "おと"), ("合図", "あいず"), ("向かい風", "むかいかぜ"), ("切って", "きって"),
    ("走る", "はしる"), ("名前", "なまえ"), ("明日", "あした"), ("飛び込め", "とびこめ"),
    ("汗ばんだ", "あせばんだ"), ("揺れて", "ゆれて"), ("僕ら", "ぼくら"), ("声", "こえ"),
    ("越える", "こえる"), ("風", "かぜ"), ("海", "うみ"), ("君", "きみ"),
    ("朝", "あさ"), ("灯り", "あかり"), ("灯", "あかり"), ("扉", "とびら"), ("鍵", "かぎ"),
    ("まくり上げ", "まくりあげ"), ("自販機", "じはんき"), ("指先", "ゆびさき"), ("温め", "あたため"),
    ("雨上がり", "あめあがり"), ("押して", "おして"), ("歩く", "あるく"), ("半分", "はんぶん"),
    ("流れる", "ながれる"), ("流れて", "ながれて"), ("古い", "ふるい"), ("映し出す", "うつしだす"),
    ("一番星", "いちばんぼし"), ("本屋", "ほんや"), ("越し", "ごし"), ("並んだ", "ならんだ"),
    ("伸びて", "のびて"), ("小銭", "こぜに"), ("静か", "しずか"), ("鳴って", "なって"),
    ("鳴り", "なり"), ("隅っこ", "すみっこ"), ("小さく", "ちいさく"), ("丸", "まる"),
    ("今夜", "こんや"), ("秘密", "ひみつ"), ("端", "はし"), ("遠く", "とおく"),
    ("遠い", "とおい"), ("遠ざかる", "とおざかる"), ("灯台", "とうだい"), ("瞬く", "またたく"),
    ("伝う", "つたう"), ("鼓動", "こどう"), ("速く", "はやく"), ("吸い込んだ", "すいこんだ"),
    ("夜風", "よかぜ"), ("胸", "むね"), ("奥", "おく"), ("澄ませる", "すませる"),
    ("次の", "つぎの"), ("電車", "でんしゃ"), ("曲がって", "まがって"), ("曲がり", "まがり"),
    ("曲がる", "まがる"), ("前に", "まえに"), ("残った", "のこった"), ("信じて", "しんじて"),
    ("行き先", "いきさき"), ("知らなくて", "しらなくて"), ("言えなかった", "いえなかった"),
    ("想い", "おもい"), ("乗せて", "のせて"), ("歌う", "うたう"),
    ("二時", "にじ"), ("過ぎて", "すぎて"), ("誰も", "だれも"), ("高架", "こうか"),
    ("切り替わる", "きりかわる"), ("波音", "なみおと"), ("払う", "はらう"), ("霧", "きり"),
    ("標識", "ひょうしき"), ("後ろ", "うしろ"), ("光", "ひかり"), ("最後", "さいご"),
    ("夜明け", "よあけ"), ("滑り込む", "すべりこむ"), ("滑り込み", "すべりこみ"),
    ("苔", "こけ"), ("石段", "いしだん"), ("刻まれた", "きざまれた"), ("文字", "もじ"),
    ("回廊", "かいろう"), ("錆びた", "さびた"), ("回し", "まわし"), ("開ければ", "あければ"),
    ("開けて", "あけて"), ("止まった", "とまった"), ("数え出す", "かぞえだす"),
    ("剥がれて", "はがれて"), ("止め", "とめ"), ("摘んだ", "つんだ"), ("揺らす", "ゆらす"),
    ("紙", "かみ"), ("黙って", "だまって"), ("結び直す", "むすびなおす"), ("巻いて", "まいて"),
    ("曇った", "くもった"), ("描いた", "えがいた"), ("濡らす", "ぬらす"), ("春", "はる"),
    ("墨", "すみ"), ("香り", "かおり"), ("揺れた", "ゆれた"), ("鐘", "かね"),
    ("越えて", "こえて"), ("竹", "たけ"), ("渡る", "わたる"), ("微笑めば", "ほほえめば"),
    ("溶ける", "とける"), ("面", "めん"),
]

SMALL_Y_KANA = set("ゃゅょぁぃぅぇぉャュョァィゥェォ")

KANA_TO_ROMAJI: dict[str, str] = {
    "あ": "a", "い": "i", "う": "u", "え": "e", "お": "o",
    "か": "ka", "き": "ki", "く": "ku", "け": "ke", "こ": "ko",
    "さ": "sa", "し": "shi", "す": "su", "せ": "se", "そ": "so",
    "た": "ta", "ち": "chi", "つ": "tsu", "て": "te", "と": "to",
    "な": "na", "に": "ni", "ぬ": "nu", "ね": "ne", "の": "no",
    "は": "ha", "ひ": "hi", "ふ": "fu", "へ": "he", "ほ": "ho",
    "ま": "ma", "み": "mi", "む": "mu", "め": "me", "も": "mo",
    "や": "ya", "ゆ": "yu", "よ": "yo",
    "ら": "ra", "り": "ri", "る": "ru", "れ": "re", "ろ": "ro",
    "わ": "wa", "を": "o", "ん": "n", "っ": "q", "ー": "-",
    "が": "ga", "ぎ": "gi", "ぐ": "gu", "げ": "ge", "ご": "go",
    "ざ": "za", "じ": "ji", "ず": "zu", "ぜ": "ze", "ぞ": "zo",
    "だ": "da", "ぢ": "ji", "づ": "zu", "で": "de", "ど": "do",
    "ば": "ba", "び": "bi", "ぶ": "bu", "べ": "be", "ぼ": "bo",
    "ぱ": "pa", "ぴ": "pi", "ぷ": "pu", "ぺ": "pe", "ぽ": "po",
    "きゃ": "kya", "きゅ": "kyu", "きょ": "kyo",
    "しゃ": "sha", "しゅ": "shu", "しょ": "sho",
    "ちゃ": "cha", "ちゅ": "chu", "ちょ": "cho",
    "にゃ": "nya", "にゅ": "nyu", "にょ": "nyo",
    "ひゃ": "hya", "ひゅ": "hyu", "ひょ": "hyo",
    "みゃ": "mya", "みゅ": "myu", "みょ": "myo",
    "りゃ": "rya", "りゅ": "ryu", "りょ": "ryo",
    "ぎゃ": "gya", "ぎゅ": "gyu", "ぎょ": "gyo",
    "じゃ": "ja", "じゅ": "ju", "じょ": "jo",
    "びゃ": "bya", "びゅ": "byu", "びょ": "byo",
    "ぴゃ": "pya", "ぴゅ": "pyu", "ぴょ": "pyo",
}

EN_UNSTRESSED_WORDS = {
    "a", "an", "the", "to", "in", "on", "at", "of", "for", "and", "or", "but",
    "is", "are", "was", "were", "be", "as", "by", "from", "with", "my", "your",
    "our", "their", "his", "her", "its", "we", "you", "they", "it", "that",
}


def _katakana_to_hiragana(text: str) -> str:
    out: list[str] = []
    for ch in text:
        code = ord(ch)
        if 0x30A1 <= code <= 0x30F6:
            out.append(chr(code - 0x60))
        else:
            out.append(ch)
    return "".join(out)


_EXPLICIT_JA_READING_RE = re.compile(
    r"([\u4e00-\u9fff々〆ヵヶ]+)[\(（\[《]([\u3040-\u30ffー]+)[\)）\]》]"
)
_KANJI_RE = re.compile(r"[\u4e00-\u9fff]")


def split_japanese_morae(text: str) -> list[tuple[str, str, int]]:
    """Splits a Japanese phrase into exact Mora units `(surface_mora, romaji, pitch_accent_hint)`.

    Supports explicit furigana readings such as `終電(しゅうでん)` or `花火（はなび）`.
    Unresolved kanji outside `JA_KANJI_LEXICON` remain as CJK characters with `romaji='?<kanji>'`
    so callers can flag them as pending reading confirmation instead of silently treating them as 1 Mora.
    """
    # 1. Expand explicit furigana/kana annotations like 漢字(かんじ) / 漢字（かんじ） / 漢字[かんじ]
    normalized = _EXPLICIT_JA_READING_RE.sub(lambda m: m.group(2), text)
    # 2. Apply built-in curated kanji reading lexicon (longest matches first)
    for kanji, reading in sorted(JA_KANJI_LEXICON, key=lambda kv: len(kv[0]), reverse=True):
        normalized = normalized.replace(kanji, reading)

    morae: list[tuple[str, str, int]] = []
    clean = re.sub(r"[^\u3040-\u30ff\u4e00-\u9fffー]", "", normalized)
    i = 0
    n = len(clean)
    while i < n:
        ch = clean[i]
        if i + 1 < n and clean[i + 1] in SMALL_Y_KANA and not _KANJI_RE.match(ch):
            mora_str = ch + clean[i + 1]
            i += 2
        else:
            mora_str = ch
            i += 1
        hira = _katakana_to_hiragana(mora_str)
        if _KANJI_RE.search(hira):
            romaji = f"?{mora_str}"
        else:
            romaji = KANA_TO_ROMAJI.get(hira, hira)
        # Standard Tokyo Heiban/Nakadaka approximation: Mora 0 low (0), Mora 1..k high (1), sokuon/hatsuon (0)
        idx = len(morae)
        accent = 0 if hira in ("っ", "ん") or idx == 0 else 1
        morae.append((mora_str, romaji, accent))
    return morae


def split_english_word_syllables(word: str) -> list[tuple[str, int]]:
    """Splits an English word into `(syllable_text, stress_level)` where 2=primary, 1=secondary, 0=unstressed."""
    clean = re.sub(r"[^a-zA-Z']", "", word)
    if not clean:
        return []
    low = clean.lower()
    if low in EN_UNSTRESSED_WORDS:
        return [(clean, 0)]

    # Vowel-group syllable nuclei segmentation (handles silent trailing 'e')
    core = low[:-1] if (len(low) > 3 and low.endswith("e") and not low.endswith("le") and low[-2] not in "aeiouy") else low
    groups = list(re.finditer(r"[aeiouy]+", core))
    if len(groups) <= 1:
        return [(clean, 2)]

    # Slice original word cleanly between vowel nuclei
    cuts = [0]
    for g1, g2 in zip(groups[:-1], groups[1:]):
        mid = (g1.end() + g2.start()) // 2
        cuts.append(max(cuts[-1] + 1, mid))
    cuts.append(len(clean))
    syllables = [clean[cuts[k] : cuts[k + 1]] for k in range(len(cuts) - 1) if clean[cuts[k] : cuts[k + 1]]]

    # Prefix unstressed heuristic (re-, un-, in-, de-, a-, be-, to-, a-cross, in-side, with-out, up-on)
    stress_idx = 0
    if len(syllables) >= 2 and syllables[0].lower() in ("a", "be", "de", "in", "re", "un", "with", "up", "to", "al"):
        stress_idx = 1

    result: list[tuple[str, int]] = []
    for i, syl in enumerate(syllables):
        if i == stress_idx:
            st = 2
        elif syl.lower().endswith(("ing", "ed", "ly", "tion", "ness", "er", "ment", "le")):
            st = 0
        else:
            st = 1
        result.append((syl, st))
    return result


def extract_zh_char_pinyin_and_tone(chars: str) -> list[tuple[str, str, int]]:
    """Extracts `(char, pinyin_base, sandhi_adjusted_tone)` for Chinese characters."""
    raw_tones: list[tuple[str, str, int]] = []
    if _pypinyin_fn is not None and Style is not None:
        py_list = _pypinyin_fn(chars, style=Style.TONE3, neutral_tone_with_five=True, errors="ignore")
        for ch, py_item in zip(chars, py_list):
            token_py = py_item[0] if py_item else ch
            m = re.match(r"^([a-zA-Züv]+)(\d)?$", token_py)
            if m:
                base = m.group(1)
                t_num = int(m.group(2)) if m.group(2) else 0
                if t_num == 5:
                    t_num = 0
                raw_tones.append((ch, base, t_num))
            else:
                fb = FALLBACK_ZH_PINYIN.get(ch, (ch, 1))
                raw_tones.append((ch, fb[0], fb[1]))
    else:
        for ch in chars:
            fb = FALLBACK_ZH_PINYIN.get(ch, ("la", 1))
            raw_tones.append((ch, fb[0], fb[1]))

    # Apply Mandarin 3rd-tone sandhi: consecutive 3 + 3 -> 2 + 3
    adjusted = list(raw_tones)
    for i in range(len(adjusted) - 1):
        if adjusted[i][2] == 3 and adjusted[i + 1][2] == 3:
            adjusted[i] = (adjusted[i][0], adjusted[i][1], 2)
    return adjusted


def _zh_rhyme_candidates(pinyin_base: str, original_char: str) -> list[str]:
    for ending in ("ang", "eng", "ing", "ong", "an", "en", "in", "ou", "ao", "ai", "ei", "u", "i"):
        if pinyin_base.endswith(ending) and ending in ZH_RHYME_CANDIDATES:
            return [c for c in ZH_RHYME_CANDIDATES[ending] if c != original_char][:4]
    return ["风", "光", "晚"]


def tokenize_multilingual_line(line: str, language_hint: str = "zh") -> list[LyricToken]:
    """Tokenizes a lyric line supporting zh, ja, en, or mixed bilingual lines (`zh_en`, `ja_en`)."""
    has_kana = bool(re.search(r"[\u3040-\u30ff]", line))
    is_ja_line = language_hint == "ja" or has_kana

    work_line = _EXPLICIT_JA_READING_RE.sub(lambda m: m.group(2), line) if is_ja_line else line

    tokens: list[LyricToken] = []
    # Split into runs of Latin words vs CJK/Kana runs
    chunks = re.findall(r"[A-Za-z']+|[0-9]+|[\u3040-\u30ff\u4e00-\u9fffー]+", work_line)
    for chunk in chunks:
        if re.match(r"^[A-Za-z']+$", chunk):
            for syl, stress in split_english_word_syllables(chunk):
                tokens.append(
                    LyricToken(
                        text=syl,
                        lang="en",
                        phonetic=syl.lower(),
                        tone_or_stress=stress,
                    )
                )
        elif is_ja_line:
            for mora_str, romaji, accent in split_japanese_morae(chunk):
                unresolved = romaji.startswith("?")
                tokens.append(
                    LyricToken(
                        text=mora_str,
                        lang="ja",
                        phonetic=romaji,
                        tone_or_stress=accent,
                        prosody_ok=not unresolved,
                        issue_hint=(
                            f"日语汉字『{mora_str}』未在读音词表中解析，请补充假名注音（如 {mora_str}(かな)）以确认准确 Mora 数"
                            if unresolved
                            else ""
                        ),
                    )
                )
        else:
            zh_only = "".join(re.findall(r"[\u4e00-\u9fff]", chunk))
            for ch, py_base, tone in extract_zh_char_pinyin_and_tone(zh_only):
                tokens.append(
                    LyricToken(
                        text=ch,
                        lang="zh",
                        phonetic=f"{py_base}{tone if tone else ''}",
                        tone_or_stress=tone,
                        candidates=_zh_rhyme_candidates(py_base, ch),
                    )
                )
    return tokens


def _classify_english_stress_position(
    tok: LyricToken,
    idx: int,
    group: list[LyricToken],
    beats_per_bar: int,
    accents: tuple[float, ...],
) -> tuple[bool, str]:
    """Evaluates whether an English primary stressed syllable lands on a strong beat or syncopated accent."""
    beat_in_bar = tok.beat_start % beats_per_bar
    if any(abs(beat_in_bar - sb) < 0.20 for sb in accents):
        return True, "strong_beat"

    # Syncopated off-beat accent: 8th-note push (0.5 / 1.5 / 2.5 / 3.5) with agogic or tonic emphasis
    sync_beats = (0.5, 1.5, 2.5, 3.5) if beats_per_bar >= 4 else (0.5, 1.5, 2.5)
    is_sync_slot = any(abs(beat_in_bar - sb) < 0.16 for sb in sync_beats)
    prev_tok = group[idx - 1] if idx > 0 else None
    next_tok = group[idx + 1] if idx + 1 < len(group) else None
    has_agogic_accent = tok.duration_beats >= 0.50
    has_tonic_lift = (
        (prev_tok is not None and tok.midi_pitch > prev_tok.midi_pitch)
        or (next_tok is not None and tok.midi_pitch > next_tok.midi_pitch)
    )
    if is_sync_slot and (has_agogic_accent or has_tonic_lift):
        return True, "syncopated_accent"

    # Weak metric position (e.g. unaccented beat 1/3 or unaccented subdivision)
    if any(abs(beat_in_bar - wb) < 0.20 for wb in (1.0, 3.0)):
        # Allow if clearly highlighted by both tonic lift and sustained duration over weak neighbor
        if has_agogic_accent and has_tonic_lift and tok.duration_beats >= 0.75:
            return True, "agogic_backbeat_accent"
        return False, "weak_beat_unaccented"

    return False, "weak_subdivision_unaccented"


def evaluate_and_align_section(
    section: SectionSpec,
    language_mode: str = "zh",
    beats_per_bar: int = 4,
    *,
    allow_synthetic_fill: bool = False,
    time_sig: str | None = None,
) -> dict[str, Any]:
    """Aligns section lyrics to REAL melody MIDI notes and audits trilingual prosody rules.

    By default (`allow_synthetic_fill=False`), QA NEVER synthesizes dummy melody notes for phrases
    that lack real melody notes; missing phrase melodies are explicitly reported and fail alignment.
    """
    if time_sig is not None:
        beats_per_bar = quarter_beats_per_bar(time_sig)
    accents = strong_beats(time_sig or ("3/4" if beats_per_bar == 3 else "4/4"))
    total_section_beats = float(section.bars * beats_per_bar)
    non_empty_lines = [ln for ln in (section.lyrics_lines or []) if str(ln).strip()]

    # Pure instrumental section (no lyrics) is valid as an interlude/intro/outro
    if not non_empty_lines:
        section.lyric_tokens = []
        return {
            "prosody_score": 100.0,
            "is_instrumental_section": True,
            "evaluable": False,
            "missing_melody": False,
            "missing_melody_phrases": [],
            "covered_phrase_count": 0,
            "total_phrase_count": 0,
            "token_count": 0,
            "aligned_ok_count": 0,
            "conflict_count": 0,
            "breath_ok": True,
            "breath_issues": [],
            "unresolved_ja_readings": [],
            "conflicts": [],
        }

    # Section HAS lyrics but NO melody notes -> cannot pass prosody alignment!
    if not section.melody_notes:
        section.lyric_tokens = []
        hint = f"段落 '{section.id}' 包含歌词但缺少旋律音符，无法完成词曲对位"
        beats_per_line = total_section_beats / max(1, len(non_empty_lines))
        missing_phrases = [
            {
                "section_id": section.id,
                "line_index": idx,
                "line_number": idx + 1,
                "lyric_line": ln,
                "window_beats": [round(idx * beats_per_line, 3), round((idx + 1) * beats_per_line, 3)],
                "reason": "missing_phrase_melody",
                "hint": f"段落 '{section.id}' 第 {idx + 1} 乐句缺少旋律音符",
            }
            for idx, ln in enumerate(non_empty_lines)
        ]
        return {
            "prosody_score": 0.0,
            "is_instrumental_section": False,
            "evaluable": False,
            "missing_melody": True,
            "missing_melody_phrases": missing_phrases,
            "covered_phrase_count": 0,
            "total_phrase_count": len(non_empty_lines),
            "token_count": 0,
            "aligned_ok_count": 0,
            "conflict_count": max(1, len(missing_phrases)),
            "breath_ok": False,
            "breath_issues": [],
            "unresolved_ja_readings": [],
            "conflicts": [
                {
                    "section_id": section.id,
                    "line_index": 0,
                    "token_index": 0,
                    "lang": language_mode,
                    "text": section.id,
                    "reason": "missing_melody_notes",
                    "hint": hint,
                }
            ],
        }

    notes = sorted(section.melody_notes, key=lambda x: float(x.get("beat", 0.0)))
    line_pairs: list[tuple[str, list[LyricToken]]] = []
    for line in non_empty_lines:
        toks = tokenize_multilingual_line(line, language_hint=language_mode.split("_")[0])
        if toks:
            line_pairs.append((line, toks))

    from .readings import restore_edits
    restore_edits(section, line_pairs)
    if not line_pairs:
        section.lyric_tokens = []
        hint = f"段落 '{section.id}' 歌词未解析出有效音节/Mora，无法完成词曲对位"
        return {
            "prosody_score": 0.0,
            "is_instrumental_section": False,
            "evaluable": False,
            "missing_melody": False,
            "missing_melody_phrases": [],
            "covered_phrase_count": 0,
            "total_phrase_count": 0,
            "token_count": 0,
            "aligned_ok_count": 0,
            "conflict_count": 1,
            "breath_ok": False,
            "breath_issues": [],
            "unresolved_ja_readings": [],
            "conflicts": [
                {
                    "section_id": section.id,
                    "line_index": 0,
                    "token_index": 0,
                    "lang": language_mode,
                    "text": section.id,
                    "reason": "no_evaluable_tokens",
                    "hint": hint,
                }
            ],
        }

    all_tokens: list[LyricToken] = []
    conflicts: list[dict[str, Any]] = []
    breath_issues: list[dict[str, Any]] = []
    unresolved_ja_readings: list[dict[str, Any]] = []
    missing_melody_phrases: list[dict[str, Any]] = []
    num_lines = len(line_pairs)
    beats_per_line = total_section_beats / max(1, num_lines)
    breath_ok = True

    phrase_meta: list[tuple[int, str, list[LyricToken], float, float, float | None]] = []

    for line_idx, (raw_line, group) in enumerate(line_pairs):
        win_start = line_idx * beats_per_line
        win_end = (line_idx + 1) * beats_per_line
        line_notes = [
            n
            for n in notes
            if win_start - 0.01 <= float(n.get("beat", 0.0)) < win_end - 0.01
            and float(n.get("duration", 0.5)) > 0.0
        ]
        if not line_notes:
            if not allow_synthetic_fill:
                hint = (
                    f"段落 '{section.id}' 第 {line_idx + 1} 乐句（{win_start:.1f}~{win_end:.1f} 拍）"
                    f"缺少真实旋律音符，无法完成词曲对位：{raw_line}"
                )
                missing_melody_phrases.append(
                    {
                        "section_id": section.id,
                        "line_index": line_idx,
                        "line_number": line_idx + 1,
                        "lyric_line": raw_line,
                        "window_beats": [round(win_start, 3), round(win_end, 3)],
                        "reason": "missing_phrase_melody",
                        "hint": hint,
                    }
                )
                for tok in group:
                    tok.beat_start = round(win_start, 3)
                    tok.duration_beats = 0.0
                    tok.midi_pitch = 0
                    tok.prosody_ok = False
                    tok.issue_hint = hint
                phrase_meta.append((line_idx, raw_line, group, win_start, win_end, None))
                continue

            # Explicit composition-only synthetic fill (NEVER enabled during QA evaluation!)
            usable_span = max(1.0, beats_per_line - 0.75)
            step = usable_span / max(1, len(group))
            base_pitch = int(notes[min(line_idx, len(notes) - 1)].get("pitch", 65))
            line_notes = [
                {
                    "beat": round(win_start + k * step, 3),
                    "duration": round(max(0.25, step * 0.9), 3),
                    "pitch": base_pitch,
                    "velocity": 88,
                }
                for k in range(len(group))
            ]

        # Map tokens onto real line_notes preserving true note timing/duration so breath violations are not masked
        usable_end = win_end - 0.5
        if len(group) <= len(line_notes):
            selected_notes = line_notes[: len(group)]
            for tok, n_obj in zip(group, selected_notes):
                b_start = float(n_obj.get("beat", win_start))
                raw_dur = float(n_obj.get("duration", 0.5))
                if tok.lang == "ja" and tok.text in ("っ", "ッ"):
                    raw_dur = min(raw_dur, 0.35)
                tok.beat_start = round(b_start, 3)
                tok.duration_beats = round(max(0.15, raw_dur), 3)
                tok.midi_pitch = int(n_obj.get("pitch", 64))
            true_phrase_tail = group[-1].beat_start + group[-1].duration_beats
        else:
            # More syllables/Morae than melody notes: subdivide within usable phrase span
            start_b = float(line_notes[0].get("beat", win_start))
            raw_last_tail = float(line_notes[-1].get("beat", start_b)) + float(line_notes[-1].get("duration", 0.5))
            # Respect true melody tail if melody already overflows usable_end
            span_end = max(usable_end, min(win_end, raw_last_tail)) if raw_last_tail > usable_end else usable_end
            span = max(1.0, span_end - start_b)
            step = span / len(group)
            for k, tok in enumerate(group):
                ref_note = line_notes[min(len(line_notes) - 1, int(k * len(line_notes) / len(group)))]
                dur = step * (0.6 if (tok.lang == "ja" and tok.text in ("っ", "ッ")) else 0.92)
                tok.beat_start = round(start_b + k * step, 3)
                tok.duration_beats = round(max(0.15, dur), 3)
                tok.midi_pitch = int(ref_note.get("pitch", 64))
            true_phrase_tail = max(group[-1].beat_start + group[-1].duration_beats, raw_last_tail if raw_last_tail > usable_end else 0.0)

        phrase_meta.append((line_idx, raw_line, group, win_start, win_end, true_phrase_tail))

    # Check phrase-end breathing room (>= 0.50 beat) & per-phrase linguistic-musical prosody
    for idx_m, (line_idx, raw_line, group, win_start, win_end, true_phrase_tail) in enumerate(phrase_meta):
        if true_phrase_tail is None:
            # Missing melody phrase: record conflict and keep all phrase tokens failed (never synthetic pass!)
            conflicts.append(
                {
                    "section_id": section.id,
                    "line_index": line_idx,
                    "line_number": line_idx + 1,
                    "token_index": len(all_tokens),
                    "lang": group[0].lang if group else language_mode,
                    "text": raw_line,
                    "reason": "missing_phrase_melody",
                    "hint": group[0].issue_hint if group else f"第 {line_idx + 1} 乐句缺少旋律音符",
                }
            )
            all_tokens.extend(group)
            continue

        if idx_m + 1 < len(phrase_meta) and phrase_meta[idx_m + 1][5] is not None:
            next_start = max(win_end, phrase_meta[idx_m + 1][2][0].beat_start)
        else:
            next_start = win_end
        breath_gap = round(next_start - true_phrase_tail, 3)
        if breath_gap < 0.50 - 1e-6:
            breath_ok = False
            b_hint = (
                f"第 {line_idx + 1} 乐句句尾气口不足：实际留白 {breath_gap:.2f} 拍（宪章要求 >= 0.50 拍）"
            )
            breath_issues.append(
                {
                    "section_id": section.id,
                    "line_index": line_idx,
                    "phrase_tail_beat": round(true_phrase_tail, 3),
                    "next_boundary_beat": round(next_start, 3),
                    "breath_gap_beats": breath_gap,
                    "required_beats": 0.50,
                    "hint": b_hint,
                }
            )
            conflicts.append(
                {
                    "section_id": section.id,
                    "line_index": line_idx,
                    "token_index": len(all_tokens) + len(group) - 1,
                    "lang": group[-1].lang,
                    "text": group[-1].text,
                    "reason": "insufficient_breath_room",
                    "breath_gap_beats": breath_gap,
                    "hint": b_hint,
                }
            )

        # Linguistic-Musical Prosody Audit within the phrase
        for i, tok in enumerate(group):
            was_unresolved_ja = tok.lang == "ja" and tok.phonetic.startswith("?")
            if was_unresolved_ja:
                tok.prosody_ok = False
                tok.issue_hint = (
                    f"日语汉字『{tok.text}』读音待确认（可能含多拍 Mora），请使用 漢字(かな) 注音以确保精确对拍"
                )
                unresolved_item = {
                    "section_id": section.id,
                    "line_index": line_idx,
                    "token_index": len(all_tokens) + i,
                    "text": tok.text,
                    "status": "pending_reading_confirmation",
                    "hint": tok.issue_hint,
                }
                unresolved_ja_readings.append(unresolved_item)
                conflicts.append(
                    {
                        "line_index": line_idx,
                        "token_index": len(all_tokens) + i,
                        "lang": "ja",
                        "text": tok.text,
                        "reason": "unresolved_ja_reading",
                        "hint": tok.issue_hint,
                    }
                )
                continue

            tok.prosody_ok = True
            tok.issue_hint = ""

            if tok.lang == "zh" and i > 0 and group[i - 1].lang == "zh":
                prev = group[i - 1]
                if prev.tone_or_stress != 0 and tok.tone_or_stress != 0:
                    dt = ZH_TONE_HEIGHT[tok.tone_or_stress] - ZH_TONE_HEIGHT[prev.tone_or_stress]
                    dp = tok.midi_pitch - prev.midi_pitch
                    # Severe tone inversion ("倒字"): large pitch leap >= 3 semitones opposite to strong tone contour shift
                    if (dt >= 1.5 and dp <= -3) or (dt <= -1.5 and dp >= 3):
                        tok.prosody_ok = False
                        tok.issue_hint = (
                            f"疑似中文倒字：『{prev.text}{tok.text}』声调走向({prev.tone_or_stress}->{tok.tone_or_stress})与旋律跳进({dp:+d}半音)相反；"
                            f"可微调旋律音高或换韵词 {tok.candidates[:2]}"
                        )
                        conflicts.append(
                            {
                                "line_index": line_idx,
                                "token_index": len(all_tokens) + i,
                                "lang": "zh",
                                "text": f"{prev.text}{tok.text}",
                                "reason": "zh_tone_inversion",
                                "hint": tok.issue_hint,
                            }
                        )

            elif tok.lang == "ja":
                count = len(split_japanese_morae(tok.phonetic_override)) if tok.phonetic_override else 1
                if tok.duration_beats < 0.18 * max(1, count):
                    tok.prosody_ok = False
                    tok.issue_hint = f"日语 Mora『{tok.text}』时值过短({tok.duration_beats}拍)，存在挤字风险"
                    conflicts.append(
                        {
                            "line_index": line_idx,
                            "token_index": len(all_tokens) + i,
                            "lang": "ja",
                            "text": tok.text,
                            "reason": "ja_mora_crowding",
                            "hint": tok.issue_hint,
                        }
                    )

            elif tok.lang == "en":
                beat_in_bar = round(tok.beat_start % beats_per_bar, 3)
                is_strong_beat = any(abs(beat_in_bar - sb) < 0.2 for sb in accents)
                if tok.tone_or_stress == 0 and is_strong_beat and i + 1 < len(group) and group[i + 1].lang == "en":
                    nxt = group[i + 1]
                    if nxt.tone_or_stress == 2 and tok.midi_pitch > nxt.midi_pitch + 2:
                        tok.prosody_ok = False
                        tok.issue_hint = (
                            f"英语弱读虚词『{tok.text}』占据强拍高音压过了重读音节『{nxt.text}』，建议交换重音音高或设为弱起拍"
                        )
                        conflicts.append(
                            {
                                "line_index": line_idx,
                                "token_index": len(all_tokens) + i,
                                "lang": "en",
                                "text": f"{tok.text}-{nxt.text}",
                                "reason": "en_function_word_dominance",
                                "beat": tok.beat_start,
                                "beat_in_bar": beat_in_bar,
                                "hint": tok.issue_hint,
                            }
                        )
                elif tok.tone_or_stress == 2:
                    pos_ok, pos_kind = _classify_english_stress_position(tok, i, group, beats_per_bar, accents)
                    if not pos_ok:
                        tok.prosody_ok = False
                        tok.issue_hint = (
                            f"英语主重音音节『{tok.text}』落在无强调弱位（第 {beat_in_bar:.2f} 拍，{pos_kind}），"
                            "建议对齐强拍或赋予切分重音/延音强调"
                        )
                        conflicts.append(
                            {
                                "line_index": line_idx,
                                "token_index": len(all_tokens) + i,
                                "lang": "en",
                                "text": tok.text,
                                "reason": "en_primary_stress_off_accent",
                                "position_kind": pos_kind,
                                "beat": tok.beat_start,
                                "beat_in_bar": beat_in_bar,
                                "hint": tok.issue_hint,
                            }
                        )

        all_tokens.extend(group)

    section.lyric_tokens = all_tokens
    ok_count = sum(1 for t in all_tokens if t.prosody_ok)
    raw_score = 100.0 if not all_tokens else (100.0 * ok_count / len(all_tokens))
    # Penalize short breath rooms, missing phrase melodies, and unresolved Japanese kanji
    if breath_issues:
        raw_score -= min(25.0, 8.0 * len(breath_issues))
    if missing_melody_phrases:
        raw_score = min(raw_score, max(0.0, 60.0 - 20.0 * len(missing_melody_phrases)))
    if unresolved_ja_readings:
        raw_score = min(raw_score, max(50.0, 92.0 - 6.0 * len(unresolved_ja_readings)))
    score = round(max(0.0, min(100.0, raw_score)), 1)
    covered_phrases = num_lines - len(missing_melody_phrases)
    return {
        "prosody_score": score,
        "is_instrumental_section": False,
        "evaluable": covered_phrases > 0 and len(missing_melody_phrases) == 0,
        "missing_melody": len(missing_melody_phrases) > 0,
        "missing_melody_phrases": missing_melody_phrases,
        "covered_phrase_count": covered_phrases,
        "total_phrase_count": num_lines,
        "token_count": len(all_tokens),
        "aligned_ok_count": ok_count,
        "conflict_count": len(conflicts),
        "breath_ok": breath_ok and len(missing_melody_phrases) == 0,
        "breath_issues": breath_issues,
        "unresolved_ja_readings": unresolved_ja_readings,
        "conflicts": conflicts,
    }


SCALE_SEMITONES: dict[str, list[int]] = {
    "major": [0, 2, 4, 5, 7, 9, 11],
    "minor": [0, 2, 3, 5, 7, 8, 10],
    "dorian": [0, 2, 3, 5, 7, 9, 10],
    "pentatonic_major": [0, 2, 4, 7, 9],
    "pentatonic_minor": [0, 3, 5, 7, 10],
}

NOTE_TO_PC: dict[str, int] = {
    "C": 0, "C#": 1, "Db": 1, "D": 2, "D#": 3, "Eb": 3, "E": 4,
    "F": 5, "F#": 6, "Gb": 6, "G": 7, "G#": 8, "Ab": 8, "A": 9,
    "A#": 10, "Bb": 10, "B": 11,
}


def snap_pitch_to_scale(midi_pitch: int, key_root: str = "C", scale_mode: str = "major") -> int:
    root_pc = NOTE_TO_PC.get(key_root, 0)
    intervals = SCALE_SEMITONES.get(scale_mode, SCALE_SEMITONES["major"])
    allowed_pcs = {(root_pc + iv) % 12 for iv in intervals}
    if (midi_pitch % 12) in allowed_pcs:
        return midi_pitch
    for delta in (1, -1, 2, -2):
        cand = midi_pitch + delta
        if (cand % 12) in allowed_pcs:
            return max(48, min(84, cand))
    return max(48, min(84, midi_pitch))


def auto_fix_section_prosody(
    section: SectionSpec,
    key_root: str = "F",
    scale_mode: str = "major",
    language_mode: str = "zh",
    time_sig: str = "4/4",
) -> dict[str, Any]:
    """Repairs tone inversions, Mora crowding, breath gaps, and English stress accents while staying in key."""
    audit_before = evaluate_and_align_section(section, language_mode=language_mode, time_sig=time_sig)
    if (
        audit_before["prosody_score"] >= 96.0
        and audit_before["conflict_count"] == 0
        and audit_before.get("breath_ok", True)
    ):
        return audit_before

    tokens = section.lyric_tokens
    for i in range(len(tokens)):
        cur = tokens[i]
        prev = tokens[i - 1] if i > 0 else None
        if prev is not None and cur.lang == "zh" and prev.lang == "zh" and not cur.prosody_ok:
            dt = ZH_TONE_HEIGHT[cur.tone_or_stress] - ZH_TONE_HEIGHT[prev.tone_or_stress]
            if dt >= 1.5 and cur.midi_pitch < prev.midi_pitch:
                target = prev.midi_pitch + 2
                cur.midi_pitch = snap_pitch_to_scale(target, key_root, scale_mode)
            elif dt <= -1.5 and cur.midi_pitch > prev.midi_pitch:
                target = prev.midi_pitch - 2
                cur.midi_pitch = snap_pitch_to_scale(target, key_root, scale_mode)

        elif prev is not None and prev.lang == "en" and cur.lang == "en" and not prev.prosody_ok and prev.tone_or_stress == 0:
            # Lower unstressed function word below stressed content syllable
            prev.midi_pitch = snap_pitch_to_scale(cur.midi_pitch - 2, key_root, scale_mode)

        elif cur.lang == "en" and cur.tone_or_stress == 2 and not cur.prosody_ok:
            # Give primary stressed syllable a clear tonic lift and sustained accent
            ref_pitch = prev.midi_pitch if prev is not None else cur.midi_pitch
            cur.midi_pitch = snap_pitch_to_scale(max(cur.midi_pitch, ref_pitch + 2), key_root, scale_mode)
            cur.duration_beats = max(cur.duration_beats, 0.75)

        elif cur.lang == "ja" and cur.duration_beats < 0.18:
            cur.duration_beats = 0.25

    # Sync adjusted token pitches/durations back to underlying melody_notes matched by nearest beat
    phrase_width = section.bars * quarter_beats_per_bar(time_sig) / max(1, audit_before["total_phrase_count"])
    for i, tok in enumerate(tokens):
        best_note = min(
            section.melody_notes,
            key=lambda n: abs(float(n.get("beat", 0.0)) - tok.beat_start),
            default=None,
        )
        if best_note is not None and abs(float(best_note.get("beat", 0.0)) - tok.beat_start) < 0.45:
            best_note["pitch"] = tok.midi_pitch
            if tok.lang == "en" and tok.tone_or_stress == 2 and not tok.prosody_ok:
                # An agogic accent must not eat the next syllable or the phrase's breath.
                end = (int((tok.beat_start + 0.001) / phrase_width) + 1) * phrase_width - 0.5
                if i + 1 < len(tokens):
                    end = min(end, tokens[i + 1].beat_start)
                available = end - float(best_note.get("beat", 0.0))
                if available >= 0.15:
                    best_note["duration"] = round(min(available, tok.duration_beats), 3)

    # Trim phrase-end melody note duration if breath gap < 0.50 beat
    for b_issue in audit_before.get("breath_issues", []):
        boundary = float(b_issue["next_boundary_beat"])
        tail_limit = boundary - 0.55
        for n in section.melody_notes:
            nb = float(n.get("beat", 0.0))
            nd = float(n.get("duration", 0.5))
            if nb < boundary and nb + nd > tail_limit:
                if nb <= tail_limit - 0.20:
                    n["duration"] = round(max(0.20, tail_limit - nb), 3)

    return evaluate_and_align_section(section, language_mode=language_mode, time_sig=time_sig)
