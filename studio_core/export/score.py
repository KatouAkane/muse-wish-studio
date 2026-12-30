"""Local MusicXML 4.0 partwise score and timestamped multilingual lyrics."""
from __future__ import annotations

from collections import defaultdict
import re
from xml.etree import ElementTree as ET

from ..instrument_catalog import GM_DRUM_NOTE_MAP
from ..models import WishBlueprint
from ..readings import phonetics
from ..wish_composer import transpose_note_name
from .midi_writer import TICKS_PER_BEAT as PPQ, compute_key_signature_sf


def _text(value):
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ud800-\udfff\ufffe\uffff]", "", str(value))


def lyrics_lrc(bp: WishBlueprint) -> str:
    lines = [f"[ti:{' '.join(bp.title.splitlines())}]", "[re:MuseWish Studio]"]
    offset = 0
    for section in bp.sections:
        for token in sorted(section.lyric_tokens, key=lambda t: t.beat_start):
            centis = max(0, round((offset + token.beat_start) * 6000 / bp.bpm))
            minutes, tail = divmod(centis, 6000)
            words = " ".join(token.text.splitlines())
            lines.append(f"[{minutes:02d}:{tail//100:02d}.{tail%100:02d}]{words}")
        offset += section.bars * bp.beats_per_bar()
    return "\n".join(lines) + "\n"


def _events(section, track, beats):
    if track == "chords":
        for index, ch in enumerate(section.chords):
            for pitch in ch.get("midi_voicing", []):
                yield ch.get("beat", index*beats), ch.get("duration", beats), pitch
        return
    if track == "drums":
        for bar in range(section.bars):
            fill = bar == section.bars - 1 and section.has_drum_fill and section.drum_fill_grid
            for lane, hits in (section.drum_fill_grid if fill else section.drum_grid).items():
                for i, hit in enumerate(hits[:beats*4]):
                    if hit and lane in GM_DRUM_NOTE_MAP:
                        yield bar*beats + i/4, .25, GM_DRUM_NOTE_MAP[lane]
        return
    if track == "vocal":
        # Subdivided syllables can begin between the source melody onsets.
        starts = {round(n["beat"]*PPQ) for n in section.melody_notes}
        for t in section.lyric_tokens:
            if round(t.beat_start*PPQ) not in starts:
                yield t.beat_start,t.duration_beats,t.midi_pitch
    conventional = {"vocal":section.melody_notes, "bass":section.bass_notes, "arp":section.arp_notes}
    for note in conventional.get(track, section.track_notes.get(track, [])):
        yield note["beat"], note.get("duration", .25), note.get("pitch", GM_DRUM_NOTE_MAP.get(note.get("lane"), 60))


def _el(parent, tag, text=None, **attrs):
    child = ET.SubElement(parent, tag, attrs)
    if text is not None:
        child.text = _text(text)
    return child


def _rest(measure, ticks, voice):
    if ticks > 0:
        n = _el(measure, "note")
        _el(n, "rest")
        _el(n, "duration", ticks)
        _el(n, "voice", voice)


def _measure_notes(measure, events, ticks, lyrics):
    # Pack coincident tones into chords and overlapping durations into separate voices.
    voices = []
    for (start, end), pitches in sorted(events.items()):
        lane = next((v for v in voices if v[-1][1] <= start), None)
        if lane is None:
            lane = []
            voices.append(lane)
        lane.append((start, end, pitches))
    for voice, lane in enumerate(voices or [[]], 1):
        if voice > 1:
            _el(_el(measure, "backup"), "duration", ticks)
        cursor = 0
        for start, end, pitches in lane:
            _rest(measure, start - cursor, voice)
            for i, (midi, prev, following) in enumerate(pitches):
                note = _el(measure, "note")
                if i:
                    _el(note, "chord")
                pitch = _el(note, "pitch")
                pc = midi % 12
                _el(pitch, "step", "CCDDEFFGGAAB"[pc])
                if pc in (1,3,6,8,10):
                    _el(pitch, "alter", 1)
                _el(pitch, "octave", midi // 12 - 1)
                _el(note, "duration", end - start)
                ties = (["stop"] if prev else []) + (["start"] if following else [])
                for tie in ties:
                    _el(note, "tie", type=tie)
                _el(note, "voice", voice)
                if ties:
                    notation = _el(note, "notations")
                    for tie in ties:
                        _el(notation, "tied", type=tie)
                if not i and not prev and start in lyrics:
                    token = lyrics.pop(start)
                    _el(_el(note, "lyric", number="1"), "text", token.text)
                    _el(_el(note, "lyric", number="2"), "text", phonetics(token))
            cursor = end
        _rest(measure, ticks - cursor, voice)


def musicxml(bp: WishBlueprint) -> str:
    score = ET.Element("score-partwise", version="4.0")
    _el(_el(score, "work"), "work-title", bp.title)
    parts = _el(score, "part-list")
    beats = bp.beats_per_bar()
    ticks = beats * PPQ
    numerator, denominator = bp.time_sig.split("/")
    tracks = {tr.name:tr.label or tr.name for tr in bp.tracks_mix} or {"vocal": "Melody"}
    for index, (track, name) in enumerate(tracks.items(), 1):
        part_id = f"P{index}"
        _el(_el(parts, "score-part", id=part_id), "part-name", name)
        part = _el(score, "part", id=part_id)
        number = 0
        for section in bp.sections:
            events = defaultdict(lambda: defaultdict(list))
            words = defaultdict(dict)
            for beat, duration, pitch in _events(section, track, beats):
                start = max(0, round(beat*PPQ))
                end = min(section.bars*ticks, max(start+1, round((beat+duration)*PPQ)))
                for b in range(start//ticks, (end-1)//ticks+1):
                    time = max(0, start-b*ticks), min(ticks, end-b*ticks)
                    events[b][time].append((max(12,min(127,int(pitch))), start < b*ticks, end > (b+1)*ticks))
            if track == "vocal":
                for t in section.lyric_tokens:
                    bar, pos = divmod(round(t.beat_start*PPQ), ticks)
                    words[bar][pos] = t
            for bar in range(section.bars):
                number += 1
                measure = _el(part, "measure", number=str(number))
                if bar == 0:
                    attrs = _el(measure, "attributes")
                    _el(attrs, "divisions", PPQ)
                    key = _el(attrs, "key")
                    root = transpose_note_name(bp.key_root, section.key_offset_semitones)
                    _el(key, "fifths", compute_key_signature_sf(root, bp.scale_mode)[0])
                    time = _el(attrs, "time")
                    _el(time, "beats", numerator)
                    _el(time, "beat-type", denominator)
                    clef = _el(attrs, "clef")
                    _el(clef, "sign", "F" if track == "bass" else "G")
                    _el(clef, "line", 4 if track == "bass" else 2)
                    if index == 1:
                        mark = _el(measure, "direction")
                        _el(_el(mark, "direction-type"), "rehearsal", section.label)
                        if number == 1:
                            _el(mark, "sound", tempo=str(bp.bpm))
                _measure_notes(measure, events[bar], ticks, words[bar])
    return ET.tostring(score, encoding="utf-8", xml_declaration=True).decode("utf-8")

