"""Plausibility scoring: how much does this text look like real Chinese?

The repair engine generates several candidate repairs for a garbled
string and needs a way to tell "real sentence" from "random characters
that happen to decode". The score is a per-character average built from
a simple observation: real Chinese prose is made mostly of a few
hundred very common characters, while mojibake is close to a random
draw from the whole CJK range, so it lands on uncommon characters
most of the time.

The lists below are ordered roughly by frequency. Tier 1 is the few
hundred characters that dominate everyday text; tier 2 is a broader
common set, including the traditional forms a Big5 file would use.
Nothing here needs to be perfect — the score only has to separate
"plausible" from "implausible" by a wide margin, and it does.
"""

from __future__ import annotations

import unicodedata

_TIER1 = (
    "的一是了我不在人他有这个上们来到时大地为子中你说生国年着就那"
    "和要她出也得里后自以会家可下而过天去能对小多然于心学么之都好"
    "看起发当没成只如事把还用第样道想作种开美总从无情己面最女但现"
    "前些所同日手又行意动方期它头经长儿回位分爱老因很给名法间斯知"
    "世什两次使身者被高已亲其进此话常与活正感见明问力理点些主实本"
    "公特做外孩相西果走将月十向声车全信重三机工物气每并别真打太新"
    "比才便夫再书部水像眼等体却加电界门利海受听表德少克代员许先口"
    "由死安写性马光白或住难望教命花结乐色更拉东神记处让母父应直字"
    "场平报友关放至张认接告入笑内英军候民岁往何度山觉路带万男边风"
    "解叫任金快原吃妈变通师立象数四失满战远格士音轻目条呢病始达深"
    "完今提求清王化空业思切怎非找片罗钱够藏位种行"
)

_TIER2 = (
    # More common simplified characters, loosely grouped by topic.
    "城真像什公全等长关万专东两严丰临举义乌乐乔习乡买乱争于亏云互"
    "五井亚亡交产亩享京亮亭度府底店庙康建开异弃弄式引弟张弥弯弱强"
    "弹影径待律循微德彻必志忍忘忙忠念怎急怕怜总恋恐恒恢恨恩恭息恰"
    "悦悬恶悲惊惑惨惩慈慧愚愿慎慢戏战户扎扑扔托扣执扩扫扬扰扶批技"
    "抄扭扯抓投抗折抚抛抢护报披抱抵抹拔拣担拆拇拌拍拎拐拒拖拟拜括"
    "拢拥拦拧拨择拱拳拴拷拼拾持挂指拯按挑挖挪振挽捎捏捐捕捞"
    "损捡换捣据捷采探接控推掩措描提插搜煮援敬敲施旅旋族旗早旬昨晚"
    "春夏秋冬晴阴暖凉窗户桌椅床柜碗筷锅勺盐酱醋茶酒咖啡牛奶面包"
    "米饭面条饺子汤菜肉鱼虾鸡蛋豆角茄子辣甜酸苦咸香臭干净漂亮聪明"
    "高兴快乐难过生气害怕担忧希望喜欢讨厌觉得认为知道明白忘记记得"
    "听见看见闻见摸着跑走跳站坐躺睡醒吃喝哭笑喊叫唱跳舞画写读"
    "算买卖送借还问答谢道歉请您咱俺谁哪啥咋"
    "医院学校商店饭店车站机场公园电影图书馆银行邮局超市市场街道"
    "村镇县省市自治区国家世界地球太阳月亮星星云朵雨雪冰霜雾露虹"
    "爸妈妈哥姐弟妹爷奶叔姨姑舅表亲邻居朋友同学老师学生工人农民"
    "司机警察医生护士厨师演员歌手画家作家科学家工程师律师商人"
    "手机电脑电视冰箱空调洗衣机汽车火车飞机轮船自行车摩托车"
    "红色黄色蓝色绿色白色黑色灰色粉色紫色橙色棕色金色银色"
    "东南西北左右前后上下里外中间旁边附近远近高低大小长短粗细"
    "厚薄轻重快慢深浅宽窄多少新旧好坏对错是否开关进出往返"
    "一二三四五六七八九十百千万亿零半双单整"
    "年月日时分秒周星期礼拜季度初末期间隔"
    # Common traditional forms (Big5 / Taiwan / Hong Kong text).
    "們麼這裡個為麽還讓過進遠運連邊達選遙時來對開關點線經長門問間"
    "話說語讀寫聽見馬車東電頭愛親學樂書錢機鳥魚龍雲風氣熱飯館樓層"
    "紙紅綠藍買賣貴員務勞動歷壓廠廣場園團圓圍圖壞聲備夢獎奮媽寶實"
    "審宮寬賓將爾歲島師幣幹幫並廣慶莊庫應廟廢異棄彌彎強彈徑徹恆惡"
    "驚慘懲願戲戰戶撲託執擴掃揚擾擁攔擰撥擇掛國"
)

_COMMON1 = frozenset(_TIER1)
_COMMON2 = frozenset(_TIER2) - _COMMON1


def _gb2312_level(ch: str) -> int:
    """1 or 2 for GB2312 level-1 (common) / level-2 characters, else 0.

    GB2312's two levels are a ready-made, principled common/rare
    split: level 1 holds the 3,755 characters of everyday text,
    sorted by pinyin; level 2 holds 3,008 more that show up mostly in
    names and technical terms. Deriving the sets from the codec at
    import time beats hand-writing thousands of characters.
    """
    try:
        raw = ch.encode("gb2312")
    except UnicodeEncodeError:
        return 0
    if len(raw) != 2:
        return 0
    if 0xB0 <= raw[0] <= 0xD7:
        return 1
    if 0xD8 <= raw[0] <= 0xF7:
        return 2
    return 0


def _big5_common(ch: str) -> bool:
    """True for Big5's frequently-used characters (the first block)."""
    try:
        raw = ch.encode("big5")
    except UnicodeEncodeError:
        return False
    return len(raw) == 2 and 0xA4 <= raw[0] <= 0xC6


def _build_charset_sets() -> tuple[frozenset, frozenset]:
    level1: set[str] = set()
    level2: set[str] = set()
    for codepoint in range(0x4E00, 0xA000):
        ch = chr(codepoint)
        level = _gb2312_level(ch)
        if level == 1 or _big5_common(ch):
            level1.add(ch)
        elif level == 2:
            level2.add(ch)
    return frozenset(level1), frozenset(level2)


_CHARSET_COMMON, _CHARSET_RARE = _build_charset_sets()

_CJK_PUNCT = frozenset("。，、；：？！…—·「」『』﹝﹞（）【】《》〈〉“”‘’・")
_WHITESPACE = frozenset(" \t\r\n\u3000")


def _is_cjk(ch: str) -> bool:
    o = ord(ch)
    return 0x4E00 <= o <= 0x9FFF


def char_weight(ch: str) -> float:
    """How plausible is this single character in real Chinese text?"""
    if ch in _COMMON1:
        return 3.0
    if ch in _COMMON2 or ch in _CHARSET_COMMON:
        return 1.6
    o = ord(ch)
    if 0x3200 <= o <= 0x32FF:
        # Parenthesized / circled ideographs. Real prose essentially
        # never uses them, but GBK's symbol rows produce them readily
        # when UTF-8 bytes are misread — a classic mojibake tell.
        return -2.0
    if ch == "\ufffd":
        return -10.0
    if 0xE000 <= o <= 0xF8FF:  # private use area
        return -6.0
    category = unicodedata.category(ch)
    if category == "Cc":  # control characters (whitespace handled by caller)
        return -6.0
    if ch in _CHARSET_RARE:
        return 0.7
    if _is_cjk(ch):
        return 0.25
    if 0x3400 <= o <= 0x4DBF:  # CJK extension A: real but rare
        return 0.05
    if o >= 0x20000:  # CJK extensions B and beyond: very rare in prose
        return 0.0
    if ch in _CJK_PUNCT:
        return 1.2
    if 0x20 <= o < 0x7F:  # printable ASCII
        return 1.0
    if category.startswith("P"):  # other punctuation
        return 0.8
    if 0x3040 <= o <= 0x30FF:  # hiragana / katakana
        return 0.7
    if 0xAC00 <= o <= 0xD7AF:  # hangul syllables
        return 0.7
    if 0x0400 <= o <= 0x04FF:  # cyrillic
        return 0.6
    if category == "So":  # symbols, including most emoji
        return 0.4
    if 0xA0 <= o <= 0xFF:  # latin-1 supplement: mojibake raw material
        return 0.1
    if category.startswith("L"):
        return 0.4
    return 0.2


def score(text: str) -> float:
    """Average plausibility per non-whitespace character.

    Returns 0.0 for empty or whitespace-only text. Real Chinese prose
    typically scores above 1.5; mojibake usually lands below 0.6.
    """
    total = 0.0
    n = 0
    for ch in text:
        if ch in _WHITESPACE:
            continue
        total += char_weight(ch)
        n += 1
    if n == 0:
        return 0.0
    return total / n


def cjk_count(text: str) -> int:
    return sum(1 for ch in text if _is_cjk(ch))


def common_cjk_count(text: str) -> int:
    return sum(
        1
        for ch in text
        if ch in _COMMON1 or ch in _COMMON2 or ch in _CHARSET_COMMON
    )
