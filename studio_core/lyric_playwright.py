"""Deterministic scene writing with an optional, explicitly requested JSON draft."""
import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import random
import re

from .lyric_style_linter import lint_lyrics_lines
from .rhyme_lexicon import ZH, bank

SCENES = {
    "旧书店": ("ほんや","bookshop"), "洗衣店": ("クリーニングや","laundry"),
    "自行车": ("じてんしゃ","bike"), "早餐店": ("パンや","bakery"), "橘子": ("みかん","orange"),
    "冰箱": ("れいぞうこ","fridge"), "月亮": ("つき","moon"), "校园": ("がっこう","school"),
    "栀子花": ("くちなし","gardenia"), "樱花": ("さくら","cherry tree"), "鞋带": ("くつひも","lace"),
    "渡口": ("わたしば","pier"), "码头": ("ふとう","dock"), "天台": ("おくじょう","roof"),
    "地铁": ("ちかてつ","subway"), "火车": ("きしゃ","train"), "火车站": ("えき","station"),
    "路口": ("かど","corner"), "外套": ("コート","coat"), "钥匙": ("かぎ","key"),
    "便利店": ("コンビニ","store"), "末班车": ("しゅうでん","last train"), "收据": ("レシート","slip"),
    "雨伞": ("かさ","umbrella"), "车站": ("えき","station"), "海边": ("うみべ","beach"),
    "月台": ("ホーム","platform"), "电车": ("でんしゃ","train"), "咖啡": ("コーヒー","coffee"),
    "汽水": ("ソーダ","soda"), "路灯": ("がいとう","lamp"), "窗台": ("まど","window"),
    "站台": ("ホーム","platform"), "雨": ("あめ","rain"), "雪": ("ゆき","snow"),
    "海": ("うみ","sea"), "风": ("かぜ","wind"), "猫": ("ねこ","cat"), "信": ("てがみ","letter"),
}
# A complete action is paired with its object, so a rhyme change preserves syntax.
CADENCES = {
    "an": "收起雨伞 靠着栏杆 等最后一班 走到对岸 摆好碗 关上窗帘 赶过渡船 绕过花坛",
    "ang": "推开纱窗 倚着白墙 穿过小巷 喝完热汤 走过长廊 抹掉白霜 数着海浪 留一盏灯光",
    "ou": "走到路口 牵住衣袖 抬起头 松开手 扣好纽扣 买一瓶酒 经过桥头 爬上阁楼",
    "i": "走下楼梯 数着硬币 穿上毛衣 擦亮玻璃 翻开日记 削好铅笔 拉开抽屉 看一场戏",
}
EN_ENDS = (("in the rain","on the train","down the lane","on the pane","by the drain","on the plane"),
           ("in the light","out of sight","late at night","on the right","on the flight","dressed in white"))
JA_ENDS = ("あのまち","かえりみち","きみのかぎ","しろいゆき","あおいつき","ふたりのあき","ひとりきり","よるのうみ")


def lines(wish, language, kind, sid, bars, style="", rhyme="", theme=""):
    if kind in ("Intro","Interlude"):
        return []
    text = theme or wish
    seed = hashlib.sha256((text+style).encode()).digest()
    rng = random.Random(seed + (kind if kind=="Chorus" else sid).encode())
    anchors = [w for w,(ja,en) in SCENES.items() if w in text or ja in text or re.search(r"\b"+en+r"\b",text,re.I)]
    anchors.sort(key=lambda w:(-len(w),text.find(w) if w in text else len(text)))
    anchor = anchors[0] if anchors else list(SCENES)[seed[2]%len(SCENES)]
    ja,en = SCENES[anchor]
    if not anchors or theme:
        if m := re.search(r"(?:about|the|my|our|your) +([a-z]{3,14})",text,re.I):
            en=m[1].lower()
        if m := re.search(r"[ァ-ヶー]{2,7}",text):
            ja=m[0]
        if theme and re.fullmatch("[a-zA-Z]{2,16}",theme):
            en=theme.lower()
        if theme and re.fullmatch("[ぁ-ヿ]{2,8}",theme):
            ja=theme
    raw = re.search(r"[「《“](.{1,8})[」》”]|(?:关于|写给|想起|描写)([一-龥]{2,5})",text)
    if theme or raw:
        anchor = (theme or raw[1] or raw[2])[:8]
    elif not anchors:
        obj = re.search(r"[一-龥]{2,5}(?:车|桥|花|街|店|伞|巷|船|灯|杯|山|湖|湾|茶|岛|港|树|鞋|楼|河)",text)
        if obj:
            anchor = obj[0]
    anchor = re.sub("[^一-龥]","",anchor) or "窗台"
    season = next((s for s in "夏夜 初春 深秋 冬天 黄昏 清晨 凌晨 傍晚 雨后 午后".split() if s in text),
                  rng.choice(("那天","清早","傍晚","天黑前")))
    action = next((s for s in "听见 想起 看见 闻到 等着 记得".split() if s in text),"想起")
    feeling = "舍不得" if re.search("离别|告别|想念|遗憾",text) else "还想"
    if rhyme and rhyme not in ZH:
        raise ValueError("未知韵部")
    rhyme = rhyme or list(CADENCES)[seed[0]%4]
    endings = CADENCES[rhyme].split() if rhyme in CADENCES else [
        "画下"+w for w in bank("zh",rhyme) if len(w)==2]
    rng.shuffle(endings)
    detail = next((a for a in anchors if a not in anchor and anchor not in a),"")
    role = "Later" if kind=="Verse" and not sid.endswith("_1") else kind
    starts = {
        "Verse": [season+"的"+anchor+"，我","你说冷，我","隔着人群看你","听到铃响才"],
        "Later": ["第二年路过"+anchor+"，我","换了新鞋又","你走以后我学会","这回我一个人"],
        "PreChorus": ["再等一会儿再","听你数到三就","差一点就能","你说别急着"],
        "Chorus": [action+anchor+"，就","陪我再","我"+feeling+"和你","像那天一样"],
        "Bridge": ["要是那天没","会是谁替我","镜子里的人还在","我没问你为何"],
        "Outro": ["最后一次经过"+anchor+"，我","天亮之前我"],
    }.get(role,["我","你"])
    if detail and role in ("Verse","Later","Chorus"):
        starts[1] = ("你指着" if role=="Verse" else "又想起")+detail+"，我"
    jp = {"Verse":ja+"のそば","Later":"あれからまた","Chorus":ja+"をおもう",
          "PreChorus":"あとすこし","Bridge":"もしも","Outro":"さよなら"}.get(role,ja)
    english = {"Verse": "I saw the "+en, "Later":"A year went by","Chorus":"Back to the "+en,
               "PreChorus":"Wait for me","Bridge":"Who left a note","Outro":"One last look"}.get(role,"Hold on")
    en_end = EN_ENDS[seed[1]%2]
    en_starts = {"in the rain":"We missed the bus", "on the train":"You left your coat",
                 "down the lane":"We raced our bikes", "on the pane":"Your name in steam",
                 "by the drain":"Two paper boats", "on the plane":"I read your note",
                 "in the light":"Your keys still shine", "out of sight":"The last bus slipped",
                 "late at night":"Your call came through", "on the right":"Your old house stood",
                 "on the flight":"I kept your seat", "dressed in white":"You waved goodbye"}
    en_offset = rng.randrange(len(en_end))
    output = []
    for i in range(max(1,bars//2)):
        lang = "en" if language.endswith("_en") and i%2 else language.split("_")[0]
        if lang=="ja":
            line = (jp if i%4==0 else rng.choice(("まだ","そっと","きょうも","ゆれる","ぼくの")))+"、"+JA_ENDS[(seed[3]+i)%len(JA_ENDS)]
        elif lang=="en":
            index = i//(2 if "_" in language else 1)
            tail = en_end[(en_offset+index)%len(en_end)]
            if index%4==0:
                tail = en_end[0] if tail in ("dressed in white","on the plane","on the flight") else tail
                line = english+" "+tail
            else:
                line = en_starts[tail]+" "+tail
        else:
            line = starts[i%len(starts)] + endings[i%len(endings)]
            if i>=len(starts):
                line = rng.choice(("后来","有时","如今","那晚"))+line
        if lint_lyrics_lines([line])["p0_count"]:
            line = "我"+endings[i%len(endings)]
        output.append(line)
    return output


def screenplay(wish, language, form, compose, meter):
    from .providers import OpenAICompatLLMProvider
    from .prosody_guard import evaluate_and_align_section
    from .wish_composer import CHORD_QUALITY_INTERVALS
    provider = OpenAICompatLLMProvider()
    if not provider.is_configured():
        return None
    plan = {sid:dict(kind=k,lines=max(1,bars//2),chords=ch) for sid,k,_,bars,_,ch,_ in form
            if k not in ("Intro","Interlude")}
    prompt = json.dumps(dict(wish=wish,language=language,sections=plan),ensure_ascii=False)
    instruction = ("Return JSON keyed by each section id, with lyrics (array matching line count) and chords "
                   "(array of chord symbols). Write short original rhymed lines with everyday objects, "
                   "a recurring chorus image and an evolving story. Japanese in kana. Use chord extensions.")
    max_retries = 2
    for _ in range(max_retries):
        try:
            with ThreadPoolExecutor(1) as pool:
                result = pool.submit(asyncio.run, provider.complete_structured(instruction,prompt)).result()
            for sid,item in plan.items():
                row = result[sid]
                words,chords = row["lyrics"],row["chords"]
                if (not isinstance(words,list) or len(words)!=item["lines"] or
                        any(not isinstance(w,str) or not 0<len(w.strip())<=96 for w in words)
                        or lint_lyrics_lines(words)["issues"] or not isinstance(chords,list) or not 1<=len(chords)<=32
                        or any(not (m:=re.fullmatch(r"[A-G][#b]?(.*)",s)) or m[1] not in CHORD_QUALITY_INTERVALS for s in chords)):
                    raise ValueError
            sections = compose({k:result[k] for k in plan})
            for sec in sections:
                if sec.lyrics_lines:
                    audit = evaluate_and_align_section(sec,language,time_sig=meter)
                    if audit["prosody_score"]<90 or not audit["breath_ok"]:
                        raise ValueError
            return sections
        except Exception:
            prompt += "\nPrevious attempt did not pass local checks. Shorten lines and verify all IDs."
    return None
