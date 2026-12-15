"""Bunko 1.x projection. Never retain file paths, provider settings or arbitrary metadata."""
import json
import re
import struct
import zlib

MAX_IMAGE=32<<20


def label(s):
    if not isinstance(s,str) or len(s)>512 or re.search(
            r"(?i)(?:[\\/\x00-\x1f]|sk-[\w-]{10}|bearer |api[_ -]?key|password|token\s*[:=])",s):
        raise ValueError("角色文本含路径、凭据或非法字符")
    return s.strip()


def profiles(raw):
    if len(raw)>256<<10:
        raise ValueError("角色文件过大")
    data=json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data,dict):
        raise ValueError("需要 visual_dna.json 对象")
    # Bunko exports a collection or a single-card envelope. Comfy's sheet is flat.
    if "character" in data and "characters" in data:
        raise ValueError("角色集合与单卡不可同时出现")
    rows=data.get("characters",[data.get("character",data)])
    if not isinstance(rows,list) or not 1<=len(rows)<=64:
        raise ValueError("角色列表无效")
    result=[]
    for c in rows:
        if not isinstance(c,dict):
            raise ValueError("角色结构无效")
        name=label(c.get("name_zh") or c.get("name") or c.get("name_en"))
        if not name or len(name)>80:
            raise ValueError("角色名无效")
        palette=c.get("palette_hex",c.get("paletteHex",c.get("colors",[])))
        if isinstance(palette,dict):
            palette=list(palette.values())
        if not isinstance(palette,list) or any(not re.fullmatch("#[a-fA-F0-9]{6}",str(p)) for p in palette):
            raise ValueError("配色必须为六位 HEX")
        def items(values):
            if isinstance(values,str):
                values=[values]
            if not isinstance(values,list):
                raise ValueError("角色标签格式错误")
            return [label(v.get("name") if isinstance(v,dict) else v) for v in values[:8]]
        props=items(c.get("signature_props",c.get("props",data.get("signature_props",[]))))
        arc=items(c.get("emotional_arc",c.get("signature_expressions",[])))
        tags=items(c.get("immutable_identity_tags",c.get("identityTags",c.get("tags",[]))))
        role=label(c.get("role",""))
        color=(palette or ["#508391"])[0]
        cool=int(color[5:],16)>int(color[1:3],16)
        ref=c.get("locked_ref_image", c.get("referenceImage"))
        if not ref or (not isinstance(ref,str) or not re.fullmatch(r"[\w ()-]{1,125}\.(png|jpe?g)",ref,re.I)):
            # Absolute paths and traversal are never opened on the user's machine.
            ref=None
        result.append(dict(name=name,role=role,tags=tags,props=props,emotional_arc=arc,colors=palette[:8],
            pack="cinematic_orchestral" if cool else "indie_folk_ballad",mode="minor" if cool else "major",
            seed="，".join([name,role,*["「"+s+"」" for s in props[:2]],*arc[:2]])[:1800],
            locked_ref_image=ref))
    return result


def read_character_slot(directory, filename):
    """Read only an explicitly selected file; never follow references in its payload."""
    from .safe_fs import safe_read_bytes

    if not isinstance(filename, str) or not (
        filename == "visual_dna.json" or
        re.fullmatch(r"[\w ()-]{0,120}\.character-card\.json", filename)
    ):
        raise ValueError("请选择 visual_dna.json 或 .character-card.json 文件名")
    return profiles(safe_read_bytes(directory, filename, max_bytes=256 << 10))


def checked_png(raw):
    """Accept browser-rasterized RGB(A) PNG only. Drop metadata and animation chunks."""
    if len(raw)>MAX_IMAGE or raw[:8]!=b"\x89PNG\r\n\x1a\n":
        raise ValueError("需要 PNG 图片")
    pos=8
    result=bytearray(raw[:8])
    stream=zlib.decompressobj()
    remaining=None
    while pos+12<=len(raw):
        size=int.from_bytes(raw[pos:pos+4],"big")
        chunk=raw[pos:pos+12+size]
        kind=chunk[4:8]
        if len(chunk)!=size+12 or zlib.crc32(chunk[4:-4])!=int.from_bytes(chunk[-4:],"big"):
            break
        if kind==b"IHDR" and pos==8 and size==13:
            w,h,bits,mode,comp,filt,interlace=struct.unpack(">IIBBBBB",chunk[8:-4])
            if not 0<w*h<=16777216 or max(w,h)>8192 or bits!=8 or mode not in (2,6) or comp or filt or interlace:
                break
            stride=w*(3 if mode==2 else 4)+1
            remaining=stride*h
        elif remaining is None:
            break
        elif kind==b"IDAT":
            try:
                block=stream.decompress(chunk[8:-4],remaining+1)
            except zlib.error as exc:
                raise ValueError("封面像素数据损坏") from exc
            if len(block)>remaining or stream.unused_data or any(t>4 for t in block[remaining%stride::stride]):
                break
            remaining-=len(block)
        elif kind==b"IEND" and not size and remaining==0 and stream.eof and pos+12==len(raw):
            return bytes(result+chunk)
        elif kind[0]&32:
            pos+=len(chunk)
            continue
        else:
            break
        result.extend(chunk)
        pos+=len(chunk)
    raise ValueError("封面损坏或图片尺寸超限")
