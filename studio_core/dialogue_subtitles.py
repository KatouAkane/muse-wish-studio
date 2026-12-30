"""Deterministic, plain-text bilingual ASS and WebVTT for authored G21 cues."""
from __future__ import annotations

from html import escape

from .dialogue_timeline import Cue, ROLE_ID, caption_text

ASS_HEADER = """[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: BottomBilingual,sans-serif,46,&H00FFFFFF,&H00FFFFFF,&H00111111,&H80000000,0,0,0,0,100,100,0,0,1,3,0,2,144,144,108,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
# Do not rely on libass-only escapes. Fullwidth equivalents render literally.
_ASS_LITERAL = str.maketrans({"{": "｛", "}": "｝", "\\": "＼"})


def _ass_time(value: int) -> str:
    sec, cs = divmod(value, 100)
    minutes, sec = divmod(sec, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02}:{sec:02}.{cs:02}"


def _vtt_time(value: int) -> str:
    sec, ms = divmod(value, 1000)
    minutes, sec = divmod(sec, 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{sec:02}.{ms:03}"


def _span(cue: Cue, rate: int, scale: int) -> tuple[int, int]:
    # Floor start/ceil end so quantization never drops the edge of a spoken cue.
    return cue.start * scale // rate, (cue.end * scale + rate - 1) // rate


def render(cues: tuple[Cue, ...], rate: int) -> tuple[bytes, bytes]:
    if type(rate) is not int or not 16000 <= rate <= 48000:
        raise ValueError("Invalid subtitle scene")
    a = [ASS_HEADER]
    v = ["WEBVTT\n\n"]
    prev_ass_end = prev_vtt_end = 0
    for cue in cues:
        a0, a1 = _span(cue, rate, 100)
        v0, v1 = _span(cue, rate, 1000)
        role, line_id = cue.line.character_id, cue.line.line_id
        if (not ROLE_ID.fullmatch(role) or not ROLE_ID.fullmatch(line_id)
                or not prev_ass_end <= a0 < a1 or not prev_vtt_end <= v0 < v1):
            raise ValueError("Subtitle cues must be positive, ordered and non-overlapping")
        zh, ja = caption_text(cue.line.zh), caption_text(cue.line.ja)
        plain_ass = r"\N".join(t.translate(_ASS_LITERAL) for t in (ja, zh))
        a.append(f"Dialogue: 0,{_ass_time(a0)},{_ass_time(a1)},BottomBilingual,{role},0,0,0,,{plain_ass}\n")
        # Only this owned template may emit markup. Speaker IDs are ASCII;
        # authored text is escaped, including any greater-than in an arrow.
        payload = "\n".join(f'<lang {lang}>{escape(t, quote=False)}</lang>'
                            for lang, t in (("ja", ja), ("zh", zh)))
        v.append(f"{line_id}\n{_vtt_time(v0)} --> {_vtt_time(v1)} line:90%,end "
                 f"position:50%,center size:85% align:center\n<v {role}>{payload}</v>\n\n")
        prev_ass_end, prev_vtt_end = a1, v1
    return "".join(a).encode("utf-8"), "".join(v).encode("utf-8")
