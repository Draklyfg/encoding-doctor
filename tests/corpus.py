"""Test corpus: clean texts plus generators that garble them.

The garbling generators model what actually happens to files in the
wild. Two flavours:

- Strict codec garbling: ``text.encode('utf-8').decode('gb18030')``
  and friends. Many real texts cannot be garbled this way at all —
  the mis-decoding hits a byte pair that does not exist and the
  would-be garbler errors out (which is why the text survived). The
  ``select`` helper keeps only the samples a given garbler can
  actually produce.

- Tolerant garbling: browsers and Windows decode GBK/Big5 greedily,
  emitting U+FFFD where a pair is unassigned. ``tolerant_garble``
  reproduces that, including the 0x80 -> euro sign rule for GBK.
  Samples garbled this way usually lose a character or two; they are
  used for the partial-repair tests, not the exact-restore ones.
"""

from __future__ import annotations

CLEAN_CHINESE = [
    "你好，世界！",
    "欢迎来到北京。",
    "今天天气不错。",
    "测试一下这段文字。",
    "他说的话让我想了很久，最后还是决定去试一试。",
    "窗外下着小雨，路上行人匆匆，谁也没有停下脚步。",
    "这家小店的面条特别好吃，老板人也热情。",
    "她把信折好，放进信封，贴上邮票，投进邮筒。",
    "故事的结尾，所有人都回到了各自的生活。",
    "月亮升起来了，照在静静的湖面上。",
    "我们约好明天下午三点在图书馆门口见面。",
    "孩子们在院子里追逐打闹，笑声传出很远。",
    "老陈退休以后，每天早上都去河边钓鱼。",
    "这条路修了三年，终于通车了。",
    "他打开电脑，开始写今天的工作报告。",
    "桌上放着一杯热茶和一本翻旧了的书。",
    "飞机晚点了两个小时，他只好在机场等着。",
    "奶奶做的饺子，皮薄馅大，一口一个。",
    "春天来了，花儿都开了，蜜蜂忙着采蜜。",
    "这个问题看起来简单，做起来并不容易。",
    "大家排好队，一个一个慢慢来，不要挤。",
    "他跑得满头大汗，终于赶上了最后一班车。",
    "我们把桌子搬到院子里，在星空下吃晚饭。",
    "海浪拍打着礁石，发出哗哗的响声。",
    "这本书我看了一半，剩下的明天再看。",
    "夜色降临，城市的灯光一盏盏亮起来，像是星星落在了地上。",
    "学习编程并不难，难的是坚持下去。",
    "妈妈做的红烧肉是世界上最好吃的菜。",
    "他慢慢地站了起来，看着远方。",
    "师傅，麻烦去火车站，赶时间。",
    "请把窗户关上，外面风太大了。",
    "第一章 回乡\n他背着行囊，走在熟悉的小路上，心里五味杂陈。多年以后，他依然记得那天的夕阳。",
    "姓名,年龄,城市\n张小明,25,北京\n李小红,30,上海\n王大伟,28,广州\n",
]

CLEAN_TRADITIONAL = [
    "今天天氣不錯，我們一起去公園散步吧。",
    "臺灣的夜市非常有名，蚵仔煎和珍珠奶茶尤其受歡迎。",
    "這本書講的是一個關於愛與勇氣的故事，讓人看了非常感動。",
    "請問，這附近有沒有捷運站？我要去臺北車站。",
]

SUBTITLE = (
    "1\n00:00:01,000 --> 00:00:03,500\n你好，欢迎来到我的频道。\n\n"
    "2\n00:00:04,000 --> 00:00:06,200\n今天我们聊聊最近上映的那部电影。\n\n"
    "3\n00:00:07,000 --> 00:00:09,800\n说实话，结局完全出乎我的意料。\n"
)

# Short phrases — the unit at which strict garbling accidents most
# often survive (subtitle lines, chat messages, file names). Longer
# texts usually hit one impossible byte pair somewhere and the
# would-be garbler gives up, which is why they are underrepresented
# in the strict-garble selections.
CLEAN_SHORT = [
    "你好", "谢谢", "再见", "你好吗", "我很好", "吃饭了", "去学校", "看电影",
    "天气好", "下雨了", "太贵了", "便宜点", "等一下", "没问题", "不知道",
    "我想你", "回家吧", "慢慢来", "小心点", "没关系", "对不起", "不客气",
    "早上好", "晚安", "生日快乐", "新年好", "恭喜你", "加油", "小心路滑",
    "请坐", "喝茶", "看书", "听歌", "唱歌", "跳舞", "画画", "写字",
    "开门", "关窗", "下车", "上车", "排队", "让座", "问路", "指路",
    "今天很热", "明天见", "周末愉快", "一路平安", "欢迎光临", "请稍等",
    "马上就来", "稍等一下", "我到了", "你在哪", "出去走走", "回来吃饭",
    "你好嗎", "謝謝", "再見", "沒關係", "對不起", "不客氣", "早上好",
    "歡迎光臨", "請稍等", "明天見", "一路平安", "生日快樂", "新年好",
]

# Clean texts that must never be "repaired": other languages, code,
# emoji, classical Chinese, rare-but-real characters.
CLEAN_FOREIGN = [
    "今日はいい天気ですね。公園へ散歩に行きましょう。私は毎日日本語を勉強しています。",
    "経済の発展は社会の安定に重要な役割を果たしている。",
    "오늘 날씨가 좋네요. 공원에 산책하러 갑시다. 저는 매일 한국어를 공부합니다.",
    "Bonjour, ça va? Je voudrais un café et un croissant, s'il vous plaît.",
    "Guten Tag! Ich hätte gern ein Brötchen und einen Kaffee.",
    "Сегодня хорошая погода, пойдём гулять в парк.",
    "Hôm nay thời tiết đẹp, chúng ta đi dạo công viên nhé.",
    "The quick brown fox jumps over the lazy dog.",
    "def hello(name):\n    # 打印问候语\n    print(f\"你好，{name}！\")\n    return True\n",
    "今天心情不错 😀🎉 去了公园 🌳 还吃了冰淇淋 🍦 开心！✨",
    "学而时习之，不亦说乎？有朋自远方来，不亦乐乎？",
    "他姓禤，名叫曌燊，住在勐腊县的一个小村子里。",
    "这件商品售价 €59.99，折合人民币大约四百多元。",
]


def strict_garble(text: str, wrong: str) -> str | None:
    """Encode as UTF-8, decode with the wrong codec, strictly.

    Returns None when the accident cannot happen for this text (the
    byte stream hits a pair the wrong codec does not have).
    """
    try:
        return text.encode("utf-8").decode(wrong)
    except (UnicodeDecodeError, UnicodeEncodeError):
        return None


def tolerant_garble(text: str, codec: str) -> str:
    """Browser/Windows-style greedy decode of the UTF-8 bytes.

    ASCII passes through, GBK byte 0x80 becomes the euro sign, byte
    pairs are decoded greedily, and anything unassigned becomes
    U+FFFD (a character is lost, like in real life).
    """
    data = text.encode("utf-8")
    out: list[str] = []
    i = 0
    while i < len(data):
        b = data[i]
        if b < 0x80:
            out.append(chr(b))
            i += 1
            continue
        if codec == "gbk" and b == 0x80:
            out.append("€")
            i += 1
            continue
        if i + 1 < len(data):
            trail = data[i + 1]
            if codec == "gbk":
                in_range = 0x40 <= trail <= 0xFE and trail != 0x7F
            else:  # big5
                in_range = 0x40 <= trail <= 0x7E or 0xA1 <= trail <= 0xFE
            if in_range:
                try:
                    out.append(data[i:i + 2].decode(codec))
                    i += 2
                    continue
                except UnicodeDecodeError:
                    pass
        out.append("\ufffd")
        i += 1
    return "".join(out)


def garble_chain(text: str, wrong: str, times: int = 1) -> str | None:
    """Apply a strict garbling accident once or twice (double encoding)."""
    current: str | None = text
    for _ in range(times):
        if current is None:
            return None
        current = strict_garble(current, wrong)
    return current


def select(texts: list[str], garbled: list[str | None]) -> list[tuple[str, str]]:
    """Pair originals with the garblings that actually happened."""
    return [(t, g) for t, g in zip(texts, garbled) if g is not None and g != t]
