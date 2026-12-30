"""Small offline rhyme families. Rank against both adjacent sung pitches."""
import re
from functools import lru_cache
from .prosody_guard import tokenize_multilingual_line, ZH_TONE_HEIGHT
from .lyric_style_linter import lint_lyrics_lines

ZH = {
    "an": "山帆湾烟衫盐檐船棉田伞碗眼剪板岸站线扇面 半山 白帆 河湾 炊烟 衬衫 屋檐 渔船 稻田 雨伞 车站 海岸 毛线",
    "ang": "窗霜光汤箱糖墙床房廊网桨港厂巷浪帐酱烫 纱窗 冰霜 晨光 热汤 木箱 砂糖 白墙 走廊 渔网 船桨 小巷 海浪",
    "ou": "秋舟钩粥沟楼球油头邮手口酒柳狗袖扣豆肉锈 深秋 小舟 鱼钩 米粥 阁楼 皮球 路口 衣袖 纽扣 石榴 杨柳 黄豆",
    "i": "衣梯溪漆鸡梨泥旗笛皮笔椅米底雨地汽币戏蜜 毛衣 楼梯 小溪 水泥 竹笛 铅笔 木椅 白米 硬币 雾气 玻璃 抽屉",
    "a": "花纱沙鸭虾茶牙筏芽麻瓦塔把卡伞架画蜡袜坝 棉花 细纱 泥沙 绿茶 豆芽 屋瓦 灯塔 书架 油画 雨刷 头发 石坝",
    "o": "坡锅车桌窝河盒萝鹅壳果火锁朵舵座货墨课落 山坡 铁锅 单车 书桌 纸盒 苹果 门锁 花朵 角落 泡沫 可乐 灯火",
    "ie": "街鞋蝶碟爷节铁雪姐野叶页夜月戒 斜街 布鞋 蝴蝶 瓷碟 地铁 白雪 田野 书页 半夜 弯月 树叶 尾戒",
    "ai": "灰拍胎腮筛苔台牌白柴海奶摆彩带菜盖派麦 轮胎 青苔 站台 门牌 火柴 大海 牛奶 钟摆 丝带 锅盖 小麦 窗台 雪白",
    "ei": "杯灰飞碑锥梅煤雷眉围水腿尾轨嘴柜背被泪碎 茶杯 烟灰 石碑 青梅 眉尾 汽水 车轨 衣柜 棉被 眼泪 花蕊 草莓",
    "ao": "刀猫包梢腰桥桃毛苗勺岛草鸟表角票帽照道药 菜刀 书包 树梢 木桥 蜜桃 小岛 手表 墙角 车票 草帽 街道 合照",
    "en": "灯针巾心村门盆云尘人粉本枕印信镇阵 细针 毛巾 村门 脸盆 白云 灰尘 花粉 脚印 信封 小镇 路人 口琴",
    "eng": "灯风星冰厅城绳瓶棚铃井影领饼顶镜径凳巷秤 台灯 海风 流星 碎冰 空城 麻绳 玻璃瓶 门铃 倒影 屋顶 眼镜 石径",
    "ong": "钟松冬葱风铜虫笼红龙桶孔拱筒洞弄栋缝 冬 冬青 松树 时钟 青松 寒冬 洋葱 黄铜 草丛 灯笼 木桶 胡同 山洞 闹钟",
    "u": "书珠屋锅湖竹炉壶图谷鼓土伞路树雾布铺 旧书 水珠 小屋 西湖 火炉 茶壶 地图 山谷 小鼓 马路 梧桐树 白雾",
}
JA = dict(a="そら はな かさ すな やま かわ にわ うた しま なみだ まくら さくら",
          i="あき かぎ みち まち つき ゆき うみ ほし かみ ひかり てがみ かおり",
          u="ふゆ よる くつ いぬ いす かぐ みず あす ばす こっぷ きっぷ みるく",
          e="あめ かぜ いえ こえ ゆめ ふね かげ うで まめ つくえ めがね きって",
          o="まど ねこ いと おと そと いろ ひと みぞ くも とけい こころ ふくろ")
EN = dict(ain="rain train lane grain chain stain plane drain pane cane crane vein",
          ight="light night kite flight white sight bite height site bright right tight",
          ay="day bay tray gray clay way spray hay play ray sleigh stray",
          ow="snow glow row show dough toe crow flow bow throw",
          ee="key tea sea tree knee bee flea three pea fee",
          all="wall hall ball call fall shawl mall stall small tall crawl",
          air="chair air stair hair pair square pear bear fare glare wear care",
          oor="door floor shore store core drawer more roar four pour score oar",
          and_="hand sand band land strand stand brand grand planned canned",
          er="paper water letter sweater winter summer river corner silver flower sugar mirror butter pepper hammer ladder rubber thunder")


def family(word, lang):
    if lang == "en":
        low = word.lower()
        for k, words in EN.items():
            if low in words.split():
                return k
        return next((k for suffix,k in (("ite","ight"),("ane","ain"),("ay","ay"),("ow","ow"),
                    ("air","air"),("ore","oor"),("and","and_"),("er","er"),("all","all"),
                    ("ight","ight"),("ain","ain"),("ee","ee")) if low.endswith(suffix)), "")
    if lang == "ja":
        c = word.rstrip("ーんン")[-1:] or "ん"
        c = chr(ord(c)-96) if "ァ" <= c <= "ヶ" else c
        return next((k for k,row in zip("aiueo",("あかさたなはまやらわがざだばぱゃ","いきしちにひみりぎじぢびぴ",
            "うくすつぬふむゆるぐずづぶぷゅ","えけせてねへめれげぜでべぺ","おこそとのほもよろをごぞどぼぽょ")) if c in row),"")
    toks = tokenize_multilingual_line(word,"zh")
    if not toks:
        return ""
    py = toks[-1].phonetic.rstrip("012345")
    for suffix,k in (("ang","ang"),("ong","ong"),("eng","eng"),("ing","eng"),("an","an"),("un","en"),
                     ("in","en"),("en","en"),("iu","ou"),("ui","ei"),("ie","ie"),("ue","ie"),
                     ("e","o"),("v","i"),("ü","i")):
        if py.endswith(suffix):
            return k
    return next((k for k in ("ou","ao","ai","ei","a","o","i","u") if py.endswith(k)),"")


@lru_cache(maxsize=80)
def bank(lang, key):
    words = {"zh":ZH,"ja":JA,"en":EN}[lang].get(key,"").split()
    if lang == "zh" and words:
        words = [*words[0], *words[1:]]
    return {w:tuple(t.tone_or_stress for t in tokenize_multilingual_line(w,lang))
            for w in words if family(w,lang)==key and not lint_lyrics_lines([w])["p0_count"]}


def candidates(word, lang="zh", prev_pitch=0, pitch=0, next_pitch=0, prev_tone=0, next_tone=0):
    key = family(word,lang)
    tokens = tokenize_multilingual_line(word,lang)
    tones = tuple(t.tone_or_stress for t in tokens)
    def compatible(t,u,p,q):
        if not t or not u or not p or not q:
            return True
        dt = ZH_TONE_HEIGHT[t]-ZH_TONE_HEIGHT[u]
        return abs(dt)<1.5 or abs(p-q)<3 or dt*(p-q)>=0
    ranked = []
    for other, contour in bank(lang,key).items():
        if word.lower()==other or not contour or not tones:
            continue
        if lang=="zh" and not (compatible(contour[0],prev_tone,pitch,prev_pitch)
                and compatible(contour[-1],next_tone,pitch,next_pitch)):
            continue
        if lang=="en" and (len(contour)!=len(tones) or tuple(v==2 for v in contour)!=tuple(v==2 for v in tones)):
            continue
        ranked.append((abs(len(contour)-len(tones)),contour[-1]!=tones[-1],other))
    return dict(rhyme=key,candidates=[w for _,_,w in sorted(ranked)[:12]])
