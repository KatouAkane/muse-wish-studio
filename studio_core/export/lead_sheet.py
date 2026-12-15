"""Offline engraving. HTML uses one SVG per system to keep A4 page breaks musical."""
from html import escape
import math

from ..readings import phonetics
from ..prosody_guard import NOTE_TO_PC
from ..wish_composer import transpose_note_name
from .midi_writer import compute_key_signature_sf
from .score import _text

INK, ACCENT, LIGHT = "#182635", "#087469", "#53667a"
WIDTH = 990
MODES = ("dual", "jianpu", "staff")


def text(x,y,value,size=16,color=INK,align="middle",weight=500,limit=0):
    value = _text(value)
    length = sum(1 if ord(c)>1000 else .58 for c in value)*size
    fit = f' textLength="{limit}" lengthAdjust="spacingAndGlyphs"' if limit and length>limit else ""
    return (f'<text x="{x:g}" y="{y:g}" font-size="{size}" font-weight="{weight}" '
            f'fill="{color}" text-anchor="{align}"{fit}>{escape(value)}</text>')


def path(d, width=1, color=INK):
    return f'<path d="{d}" stroke="{color}" stroke-width="{width}" fill="none"/>'


def marks(t):
    return (("∨ " if t.breath_before else "") +
            {"airy":"[气]", "chest_belt":"[强]", "falsetto":"[假]"}.get(t.technique,"") +
            {"scoop":"↗", "fall_off":"↘", "portamento":"⌒"}.get(t.pitch_glide,"") +
            (" ~" if t.melisma else ""))


def staff_header(sf, sig):
    for i in range(5):
        yield path(f"M12 {66+i*10}H978", .9, LIGHT)
    # Draw the G clef as curves so a music font isn't required.
    yield path("M35 98C51 103 58 76 39 79C28 81 29 96 38 96M39 104C18 103 14 83 33 69Q50 54 38 42Q28 50 35 79L43 115Q41 128 29 119",3)
    for i,y in enumerate(([66,81,61,76,91,71,86] if sf>=0 else [86,71,91,76,96,81,101])[:abs(sf)]):
        yield text(57+10*i,y+7,"♯" if sf>=0 else "♭",21)
    for i,n in enumerate(sig.split("/")):
        yield text(66+10*abs(sf),83+i*19,n,20,weight=700)


def events(sec, start, end):
    # Keep the original token index for direct click-to-edit, even on repeated words.
    tokens = {round(t.beat_start,3):(i,t) for i,t in enumerate(sec.lyric_tokens)}
    notes = {round(n["beat"],3):(n["pitch"],n.get("duration",1)) for n in sec.melody_notes}
    for beat,(_,t) in tokens.items():
        notes.setdefault(beat,(t.midi_pitch,t.duration_beats))
    cursor = start
    for beat,(m,d) in sorted(notes.items()):
        if beat>=end or beat+d<=start:
            continue
        if beat-cursor >= .12:
            yield cursor, None, beat-cursor, None, False
        yield max(beat,start),int(m),min(end,beat+d)-max(beat,start),tokens.get(beat) if beat>=start else None,beat<start or beat+d>end
        cursor = max(cursor,beat+d)
    if end-cursor>=.12:
        yield cursor,None,end-cursor,None,False


def system(bp,si,first,count,number,mode):
    sec = bp.sections[si]
    root = transpose_note_name(bp.key_root,sec.key_offset_semitones)
    sf = compute_key_signature_sf(root,bp.scale_mode)[0]
    prev = transpose_note_name(bp.key_root,bp.sections[si-1].key_offset_semitones) if si else root
    key = (f"1 = {prev} → " if first==0 and prev!=root else "") + f"1 = {root}"
    yield text(12,21,f"{sec.label}   /   {number:02}",16,ACCENT,"start",700,500)
    yield text(973,21,f"{key}     {bp.time_sig}",16,INK,"end",600)
    staff = mode != "jianpu"
    if staff:
        yield from staff_header(sf,bp.time_sig)
    ny = 162 if staff else 88
    words = (ny+46 if mode!="staff" else 164)
    beats = bp.beats_per_bar()
    left = (86+abs(sf)*10) if staff else 12
    width = (978-left)/count
    for b in range(first,first+count):
        start = b*beats
        x0 = left+(b-first)*width
        y1,y2 = (66 if staff else 58),(106 if mode=="staff" else ny+21)
        yield path(f"M{x0} {y1}V{y2}",1,LIGHT)
        items = list(events(sec,start,start+beats))
        # Space dense syllables by rank, reserving proportional space for long notes.
        unit = (width-12)/max(1,len(items))
        xs = [x0+6+unit*.5+i*unit*.74+(beat-start)/beats*(width-12-unit)*.26 for i,(beat,*_) in enumerate(items)]
        for idx,ch in enumerate(sec.chords):
            beat = ch.get("beat",idx*beats)
            if start<=beat<start+beats:
                x = next((x for x,item in zip(xs,items) if abs(item[0]-beat)<.01),x0+32+(beat-start)*width/beats)
                yield text(max(x,x0+30),46,ch.get("symbol",""),17,ACCENT,weight=700,limit=width*.48)
        accidental = {}
        for j,(beat,m,d,token,tie) in enumerate(items):
            x = round(xs[j],2)
            space = (xs[j+1] if j+1<len(xs) else x0+width)-x
            dotted = any(abs(d-v)<.045 for v in (.375,.75,1.5,3))
            base = d/1.5 if dotted else d
            flags = min(4,max(0,round(-math.log2(max(.06,base)))))
            yield f'<g transform="translate({x},0)">'
            if staff and m is not None:
                pc = m%12
                degree = ([0,0,1,1,2,3,3,4,4,5,5,6] if sf>=0 else [0,1,1,2,2,3,4,4,5,5,6,6])[pc]
                alter = pc-[0,2,4,5,7,9,11][degree]
                standard = (1 if sf>=0 else -1) if degree in ([3,0,4,1,5,2,6] if sf>=0 else [6,2,5,1,4,0,3])[:abs(sf)] else 0
                pos = (m//12-5)*7 + degree
                y = 116-5*pos
                for yy in range(116,y+1,10) if y>=116 else range(56,y-1,-10):
                    yield path(f"M-10 {yy}H10")
                if alter!=accidental.get(pos,standard):
                    yield text(-13,y+6,{0:"♮",1:"♯",-1:"♭"}[alter],17)
                accidental[pos]=alter
                yield f'<ellipse rx="6" ry="4" transform="translate(0 {y}) rotate(-18)" stroke="{INK}" stroke-width="1.7" fill="{INK if base<1.9 else "white"}"/>'
                sign = 1 if y>86 else -1
                if base<3.9:
                    yield path(f"M{sign*5} {y}v{-sign*31}",1.6)
                    for k in range(flags):
                        yield path(f"M{sign*5} {y-sign*(31-6.5*k)}q10 {sign*5} 5.5 {sign*12.5}",1.55)
                if dotted:
                    yield text(11,y+5,"·",18)
            elif staff:
                if base>=1.9:
                    yield f'<rect x="-6" y="{76 if base>=3.9 else 81}" width="12" height="5" fill="{INK}"/>'
                elif flags:
                    yield path(f"M5 79l-6 {15+6*(flags-1)}",1.8)
                    for k in range(flags):
                        yield path(f"M{5-2*k} {79+k*6}q-8 6 -9 0q1 -5 4 1",2)
                else:
                    yield path("M-3 75l6 8 -6 6 6 4q-9 -2 -5 7",2)
                if dotted:
                    yield text(11,88,"·",18)
            if mode!="staff":
                octave,pc = divmod((m or 60)-60-NOTE_TO_PC.get(root,0),12)
                label = ("1","♯1","2","♯2","3","4","♯4","5","♯5","6","♯6","7")[pc] if m is not None else "0"
                yield text(0,ny,label+("·" if dotted and d<2 else ""),23,weight=700)
                for k in range(abs(octave) if m is not None else 0):
                    cy = ny-22-k*5 if octave>0 else ny+8+flags*4+k*5
                    yield f'<circle cy="{cy}" r="2" fill="{INK}"/>'
                for k in range(flags):
                    yield path(f"M-8 {ny+4+k*4}h16",1.8)
                for k in range(1,int(d+.08)):
                    yield text(k*space/d,ny,"–" if m is not None else "0",19)
            if tie or token and (token[1].melisma or token[1].pitch_glide=="portamento"):
                slur_y = max(words-20, (ny+12+flags*4) if mode!="staff" else 144)
                yield path(f"M0 {slur_y}q{space/2} -10 {space} 0",1.5,ACCENT)
            if token:
                i,t = token
                yield f'<g data-section="{si}" data-token="{i}">'
                for k,(value,size,color) in enumerate(((t.text,20,INK),(phonetics(t),15,LIGHT),(marks(t),14,ACCENT))):
                    yield text(0,words+k*21,value,size,color,limit=unit*.84)
                yield "</g>"
            yield "</g>"
    yield path(f"M978 {y1}V{y2}",2)


def pages(bp,mode="dual"):
    if mode not in MODES:
        raise ValueError("Invalid score mode")
    title = text(12,34,bp.title,28,INK,"start",700,630)+text(976,33,f"MUSEWISH     /     {bp.bpm} BPM",16,ACCENT,"end")
    yield 59,title+path("M12 52H978",2,INK)
    num = 1
    for si,sec in enumerate(bp.sections):
        per = 1 if max(len(sec.lyric_tokens),len(sec.melody_notes))>sec.bars*8 else 2
        for first in range(0,sec.bars,per):
            count = min(per,sec.bars-first)
            yield {"dual":268,"staff":226,"jianpu":194}[mode],"".join(system(bp,si,first,count,num,mode))
            num += count


def wrap(h,body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {h}" '
            f'font-family="Segoe UI, Microsoft YaHei, sans-serif"><rect width="100%" height="100%" fill="white"/>{body}</svg>')


def render_lead_sheet_svg(bp,mode="dual"):
    y,parts = 0,[]
    for height,body in pages(bp,mode):
        parts.append(f'<g transform="translate(0 {y})">{body}</g>')
        y += height
    return wrap(y,"".join(parts))


def systems(bp,mode):
    return "".join(wrap(h,s) for h,s in pages(bp,mode))


def render_lead_sheet_html(blueprint,qa_report=None):
    return (f'<!doctype html><meta charset="utf-8"><title>{escape(blueprint.title)}</title>' +
            f'<meta name="description" content="{escape(blueprint.wish_text)}">' +
            """<style>@page{size:A4 portrait;margin:12mm}body{max-width:990px;margin:auto}
            svg{display:block;width:100%;break-inside:avoid}nav{padding:14px;background:#182635;position:sticky;top:0}
            button{padding:8px 20px;margin-right:6px;border:none;border-radius:5px}
            @media print{nav{display:none}body{background:white}}</style>
            <nav><button onclick="showMode('jianpu')">简谱</button><button onclick="showMode('staff')">五线谱</button>
            <button onclick="showMode('dual')">双谱对照</button><button onclick="print()">打印 A4</button></nav>
            <script>function showMode(m){document?.querySelectorAll('article')?.forEach(a=>a.hidden=a?.id!==m)}</script>""" +
            "".join(f'<article id="{m}" {"" if m=="dual" else "hidden"}>{systems(blueprint,m)}</article>' for m in MODES))
