"""Candidate repair chains.

Mojibake is born when bytes written in one encoding are read as
another. If the mangled text was then saved (usually as UTF-8), the
damage is often reversible: re-encode the string with the *wrong*
codec to get the original bytes back, then decode with the *right*
one.

Each op below is one such reversal, named after the accident that
produced the garbage: "utf8-as-gbk" means the file's UTF-8 bytes were
decoded as GBK somewhere along the way, so we encode as GBK and
decode as UTF-8 to undo it. Real files sometimes went through the
same accident twice (double encoding), so candidates are generated
breadth-first up to two ops deep.

One op needs a hand-written encoder. The GBK decoding that produces
most real-world mojibake (Windows, browsers — the WHATWG decoder)
maps byte 0x80 to the euro sign, but Python's gbk/gb18030 codecs
refuse to encode "€" back to 0x80. The "gbk-win" encoder below
reproduces the Windows byte stream exactly: "€" becomes 0x80, ASCII
stays single-byte, and every other character must be a two-byte
GB18030 character.
"""

from __future__ import annotations


def _build_gbk_variants() -> dict[str, list[bytes]]:
    """Every two-byte GB18030 code that decodes to each character.

    GB18030's table contains duplicate codes: some characters can be
    written two ways (a standard code and a legacy variant code).
    The encoder always picks the standard one, but a garbled file
    may carry the variant — 阼 in a garbled file usually arrives as
    the variant code, not the canonical one. Reversing the accident
    means trying every code the decoder would have accepted.
    """
    variants: dict[str, list[bytes]] = {}
    for lead in range(0x81, 0xFF):
        for trail in range(0x40, 0xFF):
            if trail == 0x7F:
                continue
            raw = bytes((lead, trail))
            try:
                ch = raw.decode("gb18030")
            except UnicodeDecodeError:
                continue
            if len(ch) == 1:
                variants.setdefault(ch, []).append(raw)
    return variants


_GBK_VARIANTS = _build_gbk_variants()

_MAX_VARIANTS = 128


def _encode_gbk_win_variants(text: str) -> list[bytes]:
    """All plausible GBK byte streams for a garbled string.

    Most characters have exactly one code; the few with variant
    codes multiply out, capped so a pathological string cannot
    explode the search.
    """
    if len(text) > 512:
        # Variant codes are a short-string rescue. On long strings
        # the multiplication below would copy the buffer per variant;
        # the canonical code is the right bet there anyway.
        out = bytearray()
        for ch in text:
            if ch == "€":
                out.append(0x80)
            elif ord(ch) < 0x80:
                out.append(ord(ch))
            else:
                encoded = ch.encode("gb18030")
                if len(encoded) != 2:
                    raise UnicodeEncodeError(
                        "gbk-win", text, 0, len(text),
                        "not a two-byte GBK character")
                out += encoded
        return [bytes(out)]
    streams = [bytearray()]
    for ch in text:
        if ch == "€":
            options = [b"\x80"]
        elif ord(ch) < 0x80:
            options = [bytes((ord(ch),))]
        else:
            canonical = ch.encode("gb18030")
            if len(canonical) != 2:
                raise UnicodeEncodeError("gbk-win", text, 0, len(text),
                                         "not a two-byte GBK character")
            options = [canonical]
            for alt in _GBK_VARIANTS.get(ch, []):
                if alt != canonical:
                    options.append(alt)
        streams = [s + opt for s in streams for opt in options]
        if len(streams) > _MAX_VARIANTS:
            streams = streams[:_MAX_VARIANTS]
    return [bytes(s) for s in streams]


def _encode_gbk_win(text: str) -> bytes:
    return _encode_gbk_win_variants(text)[0]


_ENCODERS = {
    "gbk-win": _encode_gbk_win,
}

# (encode with, decode with, label)
_OPS: tuple[tuple[str, str, str], ...] = (
    ("gbk-win", "utf-8", "utf8-as-gbk"),
    ("gb18030", "utf-8", "utf8-as-gb18030"),
    ("big5", "utf-8", "utf8-as-big5"),
    ("cp1252", "utf-8", "utf8-as-cp1252"),
    ("latin-1", "utf-8", "utf8-as-latin1"),
    ("latin-1", "gb18030", "gbk-as-latin1"),
    ("cp1252", "gb18030", "gbk-as-cp1252"),
    ("latin-1", "big5", "big5-as-latin1"),
    ("cp1252", "big5", "big5-as-cp1252"),
    ("big5", "gb18030", "gbk-as-big5"),
    ("gb18030", "big5", "big5-as-gbk"),
)

# The fingerprint of information already lost: U+FFFD got baked into
# GBK bytes at some point. No chain can bring the original back.
LOSS_FINGERPRINT = "锟斤拷"


def _apply_op(text: str, enc: str, dec: str) -> str | None:
    try:
        if enc == "gbk-win":
            for raw in _encode_gbk_win_variants(text):
                try:
                    return raw.decode(dec)
                except UnicodeDecodeError:
                    continue
            return None
        if enc in _ENCODERS:
            raw = _ENCODERS[enc](text)
        else:
            raw = text.encode(enc)
        return raw.decode(dec)
    except (UnicodeEncodeError, UnicodeDecodeError, LookupError):
        return None


def _decode_utf8_tolerant(raw: bytes) -> str | None:
    """Decode UTF-8, trimming up to two orphan bytes at either end.

    Used only next to a known lost character: the bytes of that lost
    character can leave a partial sequence glued to the start or end
    of the surviving segment. Trimming is capped at two bytes per end
    so real content is never eaten to force a decode.
    """
    for start in range(0, min(3, len(raw) + 1)):
        for end in range(len(raw), max(start, len(raw) - 3), -1):
            try:
                return raw[start:end].decode("utf-8")
            except UnicodeDecodeError:
                continue
    return None


def _apply_op_tolerant(text: str, enc: str, dec: str) -> str | None:
    if dec != "utf-8":
        return _apply_op(text, enc, dec)
    try:
        if enc == "gbk-win":
            for raw in _encode_gbk_win_variants(text):
                decoded = _decode_utf8_tolerant(raw)
                if decoded is not None:
                    return decoded
            return None
        if enc in _ENCODERS:
            raw = _ENCODERS[enc](text)
        else:
            raw = text.encode(enc)
    except (UnicodeEncodeError, LookupError):
        return None
    return _decode_utf8_tolerant(raw)


def _acceptable(candidate: str, original: str) -> bool:
    """A candidate must not introduce fresh damage markers."""
    if "\ufffd" in candidate and "\ufffd" not in original:
        return False
    if LOSS_FINGERPRINT in candidate and LOSS_FINGERPRINT not in original:
        return False
    return True


def generate_candidates(text: str, tolerant: bool = False) -> dict[str, str]:
    """All distinct repairs reachable within two ops, label -> text.

    The identity repair is not included; callers compare candidates
    against the original themselves. A leading U+FEFF produced by a
    repair (a byte-order mark that survived the mangling) is stripped:
    it is an encoding artifact, not content.
    """
    apply_op = _apply_op_tolerant if tolerant else _apply_op
    found: dict[str, str] = {}
    seen = {text}
    frontier = [("", text)]
    for _depth in range(2):
        next_frontier: list[tuple[str, str]] = []
        for prefix, current in frontier:
            for enc, dec, label in _OPS:
                repaired = apply_op(current, enc, dec)
                if repaired is None:
                    continue
                repaired = repaired.lstrip("\ufeff")
                if not repaired or repaired in seen:
                    continue
                if not _acceptable(repaired, text):
                    continue
                seen.add(repaired)
                chain = f"{prefix}+{label}" if prefix else label
                found[chain] = repaired
                next_frontier.append((chain, repaired))
        frontier = next_frontier
    return found
