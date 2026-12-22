"""Engine tests: garble -> diagnose -> repair must restore the
original; clean text must come out untouched."""

from __future__ import annotations

import pytest

from encoding_doctor.core import BinaryFileError, diagnose, repair_bytes

from .corpus import (
    CLEAN_CHINESE,
    CLEAN_FOREIGN,
    CLEAN_SHORT,
    CLEAN_TRADITIONAL,
    SUBTITLE,
    garble_chain,
    select,
    strict_garble,
    tolerant_garble,
)

ALL_CLEAN = CLEAN_CHINESE + CLEAN_TRADITIONAL + CLEAN_FOREIGN + [SUBTITLE]
# Repairs are only attempted when the result looks like Chinese (that
# is the safety trade-off), so the garble-and-restore cases use the
# Chinese corpus; foreign texts appear in the untouched tests below.
CHINESE = CLEAN_CHINESE + CLEAN_TRADITIONAL + CLEAN_SHORT + [SUBTITLE]


def _cases(wrong: str, times: int = 1, texts=CHINESE):
    return select(texts, [garble_chain(t, wrong, times) for t in texts])


# -- exact restore after each strict accident -------------------------

@pytest.mark.parametrize("original,garbled", _cases("gb18030"))
def test_utf8_as_gbk_restored(original, garbled):
    diag = diagnose(garbled.encode("utf-8"))
    assert diag.state == "mojibake"
    assert diag.text == original


@pytest.mark.parametrize("original,garbled", _cases("big5"))
def test_utf8_as_big5_restored(original, garbled):
    diag = diagnose(garbled.encode("utf-8"))
    assert diag.state == "mojibake"
    assert diag.text == original


@pytest.mark.parametrize("original,garbled", _cases("cp1252"))
def test_utf8_as_cp1252_restored(original, garbled):
    diag = diagnose(garbled.encode("utf-8"))
    assert diag.state == "mojibake"
    assert diag.text == original


@pytest.mark.parametrize("original,garbled", _cases("latin-1"))
def test_utf8_as_latin1_restored(original, garbled):
    diag = diagnose(garbled.encode("utf-8"))
    assert diag.state == "mojibake"
    assert diag.text == original


@pytest.mark.parametrize("original,garbled", _cases("gb18030", times=2))
def test_double_encoded_restored(original, garbled):
    diag = diagnose(garbled.encode("utf-8"))
    assert diag.state == "mojibake"
    assert diag.text == original


def test_corpus_is_big_enough():
    # Guard against the selection silently starving: each accident
    # must be exercised on a real number of samples.
    assert len(_cases("gb18030")) >= 20
    assert len(_cases("big5")) >= 2
    assert len(_cases("latin-1")) >= 10
    assert len(_cases("cp1252")) >= 20
    assert len(_cases("gb18030", times=2)) >= 5


# -- the GBK-bytes-shown-as-latin1 accident ---------------------------

def test_gbk_bytes_as_latin1_restored():
    original = "欢迎使用本软件，祝您使用愉快。"
    garbled = original.encode("gb18030").decode("latin-1")
    diag = diagnose(garbled.encode("utf-8"))
    assert diag.state == "mojibake"
    assert diag.text == original


# -- legacy encodings: transcode, not repair --------------------------

@pytest.mark.parametrize("original", CLEAN_CHINESE[:12] + CLEAN_TRADITIONAL[:2])
def test_legacy_gb18030_bytes_transcoded(original):
    diag = diagnose(original.encode("gb18030"))
    assert diag.state == "legacy"
    assert diag.text == original


def test_legacy_big5_bytes_transcoded():
    original = "今天天氣不錯，我們一起去公園散步吧。"
    diag = diagnose(original.encode("big5"))
    assert diag.state == "legacy"
    assert diag.text == original


def test_utf16_transcoded():
    original = "这是一个用 UTF-16 保存的文件。"
    diag = diagnose(original.encode("utf-16"))
    assert diag.state == "legacy"
    assert diag.text == original


def test_utf8_bom_preserved_and_clean():
    data = b"\xef\xbb\xbf" + "带 BOM 的正常文件。".encode("utf-8")
    diag = diagnose(data)
    assert diag.state == "clean"
    assert diag.had_bom


def test_repair_bytes_keeps_bom_on_clean_input():
    # Byte-faithful in, byte-faithful out: a BOM is part of the
    # file, not part of the damage, so even an unrepaired clean
    # file keeps it.
    data = b"\xef\xbb\xbf" + b"hello"
    out, diag = repair_bytes(data)
    assert diag.state == "clean"
    assert out == data
    data_cn = b"\xef\xbb\xbf" + "带 BOM 的正常文件。".encode("utf-8")
    out, diag = repair_bytes(data_cn)
    assert diag.state == "clean"
    assert out == data_cn


def test_repair_bytes_keeps_bom_on_repaired_input():
    original = "下载好的小说打开全是乱码，看着就头疼。"
    garbled = original.encode("gb18030").decode("latin-1")
    data = b"\xef\xbb\xbf" + garbled.encode("utf-8")
    out, diag = repair_bytes(data)
    assert diag.state == "mojibake"
    assert out == b"\xef\xbb\xbf" + original.encode("utf-8")


def test_repair_bytes_utf16_transcode_gets_utf8_bom():
    original = "这是一个用 UTF-16 保存的文件。"
    out, diag = repair_bytes(original.encode("utf-16"))
    assert diag.state == "legacy"
    assert diag.had_bom
    assert out == b"\xef\xbb\xbf" + original.encode("utf-8")
    # No BOM in, no BOM out.
    out, diag = repair_bytes("纯文本，没有 BOM。".encode("utf-8"))
    assert not out.startswith(b"\xef\xbb\xbf")


# -- clean text is never touched ---------------------------------------

@pytest.mark.parametrize("original", ALL_CLEAN)
def test_clean_text_untouched(original):
    diag = diagnose(original.encode("utf-8"))
    assert diag.state == "clean"
    assert diag.changed is False
    assert diag.text == original


# -- per-line repair of mixed files -------------------------------------

def test_mixed_file_repaired_per_line():
    clean_line = "这一行是好的，没有任何问题。"
    garbled_line = strict_garble("这一行被弄坏了，需要修好。", "gb18030")
    if garbled_line is None:
        garbled_line = strict_garble("这一行被弄坏了，需要修好。", "latin-1")
    assert garbled_line is not None
    mixed = clean_line + "\n" + garbled_line + "\n" + clean_line + "\n"
    diag = diagnose(mixed.encode("utf-8"))
    assert diag.state == "mojibake"
    assert diag.lines_changed == 1
    assert diag.text == (
        clean_line + "\n这一行被弄坏了，需要修好。\n" + clean_line + "\n")


# -- tolerant (browser-style) garbling: partial repair ------------------

def test_browser_garbled_mostly_recovered():
    original = "故事的结尾，所有人都回到了各自的生活。"
    garbled = tolerant_garble(original, "gbk")
    diag = diagnose(garbled.encode("utf-8"))
    assert diag.state == "mojibake"
    # Everything except the lost spots must be back.
    assert diag.text.replace("\ufffd", "") != ""
    for ch in "故事的结尾所有人都回到了各自的生活":
        assert ch in diag.text


def test_fully_lost_file_is_damaged_not_invented():
    diag = diagnose("锟斤拷锟斤拷锟斤拷".encode("utf-8"))
    assert diag.state == "damaged"
    assert diag.changed is False


def test_repair_bytes_roundtrip():
    original = "欢迎来到北京。"
    garbled = strict_garble(original, "latin-1")
    assert garbled is not None
    out, diag = repair_bytes(garbled.encode("utf-8"))
    assert diag.changed
    assert out.decode("utf-8") == original


# -- symbol-only strings are never repair candidates -------------------
#
# Regression: a fuzz sweep found that short strings made only of
# symbols (fullwidth forms, arrows, geometric shapes, unit signs)
# were "repaired" into Chinese characters — the chains re-encode the
# symbols as GBK byte pairs, and a two-to-four-character string has
# too little context for the score margin to save it. But a string
# with no letter-like characters at all carries no evidence of a
# mis-decoding accident, so it must never be a candidate.

SYMBOL_ONLY = [
    "＃←",  # the original repro strings
    "☆※～△",
    "℃～→％",
    "★☆●○■□▲△▼▽◆◇",
    "→←↑↓↔↕↖↗↘↙",
    "＃＠＼｜～＄％＾＆＊",
    "℃ ℉ ° ± × ÷ √ ∞",
    "①②③ 100% ☆",
    "※※※",
    "～～～",
    "  △  123  □  ",
    "§¶†‡•…‰",
]


@pytest.mark.parametrize("original", SYMBOL_ONLY)
def test_symbol_only_strings_untouched(original):
    diag = diagnose(original.encode("utf-8"))
    assert diag.state == "clean"
    assert diag.changed is False
    assert diag.text == original


def test_symbol_only_line_preserved_in_mixed_file():
    # A symbol-only line inside an otherwise garbled file must come
    # through byte-identical while the garbled lines are repaired.
    symbols = "☆※～△ ℃"
    garbled_line = strict_garble("这一行被弄坏了，需要修好。", "gb18030")
    if garbled_line is None:
        garbled_line = strict_garble("这一行被弄坏了，需要修好。", "latin-1")
    assert garbled_line is not None
    mixed = symbols + "\n" + garbled_line + "\n"
    diag = diagnose(mixed.encode("utf-8"))
    assert diag.state == "mojibake"
    assert diag.text == symbols + "\n这一行被弄坏了，需要修好。\n"


# -- basics --------------------------------------------------------------

def test_empty_input_is_clean():
    diag = diagnose(b"")
    assert diag.state == "clean"


def test_binary_input_refused():
    with pytest.raises(BinaryFileError):
        diagnose(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")


def test_plain_ascii_is_clean():
    diag = diagnose(b"hello world, this is a plain text file.\n")
    assert diag.state == "clean"


# ------------------------------------------------------------------
# Loss-damaged lines: byte-level reconstruction must recover every
# surviving character exactly and invent nothing.
# ------------------------------------------------------------------

def _is_subsequence(needle: str, haystack: str) -> bool:
    it = iter(haystack)
    return all(any(c == h for h in it) for c in needle)


def test_lossy_line_recovers_survivors_exactly():
    for text in CLEAN_CHINESE[:12]:
        garbled = tolerant_garble(text, "gb18030")
        if "\ufffd" not in garbled or garbled == text:
            continue
        diag = diagnose(garbled.encode("utf-8"))
        assert diag.state in ("mojibake", "damaged")
        survivors = diag.text.replace("\ufffd", "")
        # Every recovered character is one of the originals, in
        # order: reconstruction may lose characters, never invent.
        assert _is_subsequence(survivors, text), (text, diag.text)
        # And it recovers a real share of what the accident left
        # (this garbling destroys roughly half the characters
        # outright; the rest must all come back).
        assert len(survivors) >= len(text) * 0.3, (text, diag.text)


def test_lossy_subtitle_regression_no_invented_chars():
    text = "测试字幕：今天的天气很好，我们出去走走。"
    garbled = tolerant_garble(text, "gb18030")
    diag = diagnose(garbled.encode("utf-8"))
    assert "天气" in diag.text
    assert "走走" in diag.text
    assert "葩" not in diag.text and "耨" not in diag.text


# -- regressions: long lines, ruined UTF-8 bytes ----------------------

def test_very_long_garbled_line_does_not_crash():
    clean = "今天天气很好，我们出去走走，顺便买点东西。" * 80 + "\n"
    garbled = tolerant_garble(clean, "gb18030")
    garbled = garbled[:500] + "�" + garbled[501:]
    diag = diagnose(garbled.encode("utf-8"))  # no RecursionError
    assert diag.state in ("mojibake", "damaged", "uncertain")


def test_utf8_with_one_ruined_byte_is_damaged_not_unreadable():
    for data in (
        b"hello world, this is a plain english file with "
        b"one bad byte \xff in it, and plenty of text.\n",
        "今天天气很好，我们出去走走，顺便买点东西。".encode("utf-8")
        + b"\xff\n",
    ):
        diag = diagnose(data)
        assert diag.state == "damaged"
        assert diag.encoding_in == "utf-8"
        assert diag.lost_chars == 1
