"""Display and sing the same token edits without changing the original lyrics."""
import re
import unicodedata

MARKS = "\u0304\u0301\u030c\u0300"


def tone(value):
    if value.endswith(tuple("012345")):
        return int(value[-1]) % 5
    return next((MARKS.index(c)+1 for c in unicodedata.normalize("NFD", value) if c in MARKS), 0)


def phonetics(t):
    value = t.phonetic_override.strip() or t.phonetic or t.text
    if t.lang == "en":
        return value if t.phonetic_override else {2:"ˈ", 1:"ˌ"}.get(t.tone_or_stress, "") + value
    if t.lang == "ja":
        from .prosody_guard import split_japanese_morae
        if re.search("[ぁ-ヿ]", value):
            return value + " " + "-".join(m[1] for m in split_japanese_morae(value))
        return value
    if not t.phonetic_override and not t.phonetic:
        from .prosody_guard import extract_zh_char_pinyin_and_tone
        parts = extract_zh_char_pinyin_and_tone(t.text)
        if parts:
            _, base, n = parts[0]
            value = base + str(n)
    if not re.fullmatch("[a-zA-ZüÜv:]+[0-5]", value):
        return value
    base = value[:-1].lower().replace("u:", "ü").replace("v","ü")
    n = tone(value)
    idx = next((base.index(v) for v in ("a","e","ou") if v in base),
               max((base.rfind(v) for v in "iouü"), default=-1))
    if not n or idx < 0:
        return base
    return unicodedata.normalize("NFC", base[:idx+1] + MARKS[n-1] + base[idx+1:])


def restore_edits(section, pairs):
    old = section.lyric_tokens
    fresh = [t for _, group in pairs for t in group]
    if [(t.lang,t.text) for t in old] != [(t.lang,t.text) for t in fresh]:
        return
    for t, src in zip(fresh, old):
        for key in ("phonetic_override","breath_before","melisma","technique","vibrato_depth","pitch_glide"):
            setattr(t, key, getattr(src, key))
        if t.lang == "zh" and t.phonetic_override:
            t.tone_or_stress = tone(t.phonetic_override)
        if t.lang == "en" and t.phonetic_override.startswith(("ˈ","ˌ")):
            t.tone_or_stress = 2 if t.phonetic_override.startswith("ˈ") else 1
        if t.lang == "ja" and re.fullmatch("[ぁ-ゖァ-ヺー]+", t.phonetic_override):
            t.phonetic = t.phonetic_override
            t.issue_hint, t.prosody_ok = "", True


def singing_lines(section, lang):
    from .prosody_guard import tokenize_multilingual_line
    cursor = 0
    for line in section.lyrics_lines:
        tokens = tokenize_multilingual_line(line, lang.split("_")[0])
        group = section.lyric_tokens[cursor:cursor+len(tokens)]
        cursor += len(tokens)
        if not any(t.phonetic_override for t in group):
            yield line
            continue
        # Retain spaces, punctuation and whole English words. Expand Japanese
        # annotations exactly as the tokenizer does before locating edited morae.
        if any(t.lang=="ja" for t in group):
            from .prosody_guard import _EXPLICIT_JA_READING_RE, JA_KANJI_LEXICON
            line = _EXPLICIT_JA_READING_RE.sub(lambda m:m.group(2),line)
            for kanji,kana in sorted(JA_KANJI_LEXICON,key=lambda kv:len(kv[0]),reverse=True):
                line = line.replace(kanji,kana)
        chunks = []
        start = 0
        for t in group:
            pos = line.find(t.text,start)
            if pos<0 or not t.text:
                continue
            chunks.append(line[start:pos])
            val = t.phonetic_override.strip()
            chunks.append((" "+phonetics(t)+" ") if val and t.lang=="zh" else val or t.text)
            start = pos+len(t.text)
        yield "".join(chunks+[line[start:]]).strip()
