"""Diagnosis pipeline: bytes in, verdict and (when safe) repair out.

A file can be wrong in three fundamentally different ways, and the
verdict keeps them apart:

- ``legacy`` — the bytes were never mangled, they are simply written
  in GB18030 / Big5 / UTF-16 instead of UTF-8. The fix is a transcode.
- ``mojibake`` — the text was decoded with the wrong codec somewhere
  and re-saved, so the characters themselves are wrong. The fix is to
  reverse the mis-decoding (see chains.py), but only when a candidate
  repair is *clearly* more plausible than the original: a healthy
  file must always come out untouched.
- ``damaged`` — replacement characters were baked in along the way.
  The original characters are gone and no honest repair exists for
  those spots. The rest of the file is still repaired when it can be,
  and the lost spots are reported, never papered over.

Anything suspicious that no candidate can confidently fix is
``uncertain``: reported, never silently rewritten.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import scoring
from .chains import LOSS_FINGERPRINT, generate_candidates

# A repair must beat the original by at least this much average score,
# and reach at least MIN_REPAIR_SCORE itself, before we trust it.
MARGIN = 0.55
MIN_REPAIR_SCORE = 0.9
# Below this average, text full of CJK characters is probably garbage
# even when we cannot repair it.
SUSPICIOUS_SCORE = 0.6


class BinaryFileError(ValueError):
    """The input looks like binary data, not text."""


@dataclass
class Diagnosis:
    state: str  # clean | mojibake | legacy | damaged | uncertain
    encoding_in: str  # utf-8 | utf-8-sig | utf-16 | gb18030 | big5 | ...
    chain: str | None = None  # winning repair chain / transcode source
    text: str = ""  # repaired text (== decoded original when clean)
    changed: bool = False
    lines_total: int = 0
    lines_changed: int = 0
    lost_chars: int = 0  # spots where the original character is gone
    sample_before: str = ""
    sample_after: str = ""
    had_bom: bool = False
    notes: list[str] = field(default_factory=list)


def _looks_binary(data: bytes) -> bool:
    return b"\x00" in data[:8192]


# Scripts whose coherent documents must never be "repaired" into
# Chinese. A GB18030 encode -> UTF-8 decode round trip can turn a
# page of Russian into plausible-looking Chinese characters; the
# score alone cannot tell that accident from a real one, but the
# script census can: a document written in one of these scripts is
# a healthy foreign text, not a patient. (Latin is absent on
# purpose: latin-1 mojibake is exactly what we repair.)
_FOREIGN_SCRIPTS = (
    (0x0400, 0x04FF),  # Cyrillic
    (0x0370, 0x03FF),  # Greek
    (0x3040, 0x30FF),  # kana
    (0xAC00, 0xD7AF),  # hangul
    (0x0600, 0x06FF),  # Arabic
    (0x0590, 0x05FF),  # Hebrew
    (0x0E00, 0x0E7F),  # Thai
    (0x0900, 0x097F),  # Devanagari
)


def _has_letter_evidence(text: str) -> bool:
    """Does this text contain anything a mis-decoding could produce?

    Every real mojibake accident leaves letter-like characters
    behind: garbled CJK ideographs, kana or hangul from a wrong
    decode, or the Latin-1 supplement letters (À-ÿ) that GBK bytes
    turn into when read as Latin-1. A string made only of symbols,
    digits and punctuation — "☆※～△", "℃～→％" — has no such
    evidence, so it can never be a repair candidate: the chains
    would happily re-encode those symbols as GBK byte pairs and
    "repair" them into Chinese characters that were never there.
    Pure symbol strings are healthy text and stay byte-identical.
    """
    for ch in text:
        if ch.isalpha():
            return True
        # À-ÿ: the mojibake raw material itself. Most are letters
        # (isalpha above); the range also catches × and ÷, which
        # show up inside genuine Latin-1 garbling.
        if 0x00C0 <= ord(ch) <= 0x00FF:
            return True
    return False


def _dominant_foreign_script(text: str) -> bool:
    foreign = 0
    other_letters = 0
    for ch in text:
        o = ord(ch)
        if any(lo <= o <= hi for lo, hi in _FOREIGN_SCRIPTS):
            foreign += 1
        elif ch.isalpha():
            other_letters += 1
    return foreign > other_letters


def _best_repair(text: str, tolerant: bool = False) -> tuple[str, str, float] | None:
    """Return (chain, repaired, gain) for the best candidate, if any
    candidate clears the safety bar. ``tolerant`` allows trimming
    orphan bytes next to an already-lost character (see chains.py)."""
    if not _has_letter_evidence(text):
        return None
    if _dominant_foreign_script(text):
        return None
    base = scoring.score(text)
    best: tuple[str, str, float] | None = None
    # Next to a known lost character, a one-character repair is
    # believable: the loss marker itself is evidence of mangling.
    min_common = 1 if tolerant else 2

    def consider(chain: str, candidate: str,
                 best: tuple[str, str, float] | None) -> tuple[str, str, float] | None:
        if scoring.common_cjk_count(candidate) < min_common:
            return best
        cand_score = scoring.score(candidate)
        gain = cand_score - base
        if cand_score < MIN_REPAIR_SCORE or gain < MARGIN:
            return best
        # Prefer the simpler explanation: each extra accident in the
        # chain must pay for itself with clearly better plausibility.
        # This stops a two-step chain from "explaining" a short string
        # as a different, equally short string of common characters.
        adjusted = gain - 0.5 * chain.count("+")
        if best is None or adjusted > best[2]:
            return (chain, candidate, adjusted)
        return best

    candidates = generate_candidates(text, tolerant=tolerant)
    # Two phases: if a one-step repair is already convincing, the
    # two-step chains (double encoding) cannot be the explanation —
    # skip them. Double-encoded text leaves the one-step result
    # still garbled, so it falls through to phase two.
    for chain, candidate in candidates.items():
        if "+" not in chain:
            best = consider(chain, candidate, best)
    if best is not None and scoring.score(best[1]) >= 2.0:
        return best
    for chain, candidate in candidates.items():
        if "+" in chain:
            best = consider(chain, candidate, best)
    return best


def _split_lines(text: str) -> list[str]:
    """Split on \\n only, keeping line endings attached.

    str.splitlines also splits on \\x0b, \\u2028 and friends, which can
    legitimately appear inside mangled text; byte-level line structure
    in real files is \\n (with an optional \\r in front of it).
    """
    parts = text.split("\n")
    lines = [part + "\n" for part in parts[:-1]]
    if parts[-1]:
        lines.append(parts[-1])
    return lines


def _first_difference(before: str, after: str) -> tuple[str, str]:
    for b, a in zip(_split_lines(before), _split_lines(after)):
        if b != a:
            return b.strip()[:60], a.strip()[:60]
    return "", ""


def _repair_line_with_holes(line: str) -> str | None:
    """Rebuild a loss-damaged line at the byte level.

    When a GBK-family decoder met a byte it could not use, it emitted
    U+FFFD and moved on by exactly one byte. So the garbled line,
    re-encoded with the GBK encoder, is the original UTF-8 byte
    stream with single-byte holes at the lost spots. Parsing that
    stream as UTF-8 — holes stay U+FFFD, every other byte must fit
    perfectly — recovers every character that was not destroyed,
    exactly, and invents nothing. If the stream does not parse end
    to end, the accident was a different one and we give up here.
    """
    from .chains import _encode_gbk_win_variants

    normalized = line.replace(LOSS_FINGERPRINT, "\ufffd")
    stream: list[int | None] = []
    for ch in normalized:
        if ch == "\ufffd":
            stream.append(None)
            continue
        try:
            raw = _encode_gbk_win_variants(ch)[0]
        except (UnicodeEncodeError, LookupError):
            return None
        stream.extend(raw)
    n = len(stream)
    if n == 0 or stream.count(None) > 60:
        return None

    # Dynamic programming over stream positions, not recursion: a
    # novel paragraph is one very long line, and a recursive parse
    # blew the interpreter stack (RecursionError, traceback and
    # all) on lines past roughly a thousand characters. Each state
    # keeps its best score and how it was reached; the winning
    # parse is walked back at the end.
    unreachable = float("-inf")
    best_score = [unreachable] * (n + 1)
    best_score[0] = 0.0
    came_from: list[tuple[int, str] | None] = [None] * (n + 1)
    for i in range(n):
        if best_score[i] == unreachable:
            continue
        b = stream[i]
        if b is not None and b < 0x80:
            transitions = [(1, chr(b), scoring.char_weight(chr(b)))]
        else:
            if b is None:
                lengths = (1, 2, 3, 4)
            elif 0xC2 <= b <= 0xDF:
                lengths = (2,)
            elif 0xE0 <= b <= 0xEF:
                lengths = (3,)
            elif 0xF0 <= b <= 0xF4:
                lengths = (4,)
            else:
                continue
            transitions = []
            for length in lengths:
                if i + length > n:
                    continue
                chunk = stream[i:i + length]
                if length == 1:
                    # A hole standing alone: an ASCII byte was lost.
                    transitions.append((1, "\ufffd", -10.0))
                    continue
                if any(cb is not None and not 0x80 <= cb <= 0xBF
                       for cb in chunk[1:]):
                    continue
                if all(cb is not None for cb in chunk):
                    try:
                        ch = bytes(chunk).decode("utf-8")  # type: ignore[arg-type]
                    except UnicodeDecodeError:
                        continue
                    if len(ch) != 1:
                        continue
                    transitions.append(
                        (length, ch, scoring.char_weight(ch)))
                else:
                    # The character straddling a hole is unknowable;
                    # mark it lost, but stay in sync so the rest
                    # parses.
                    transitions.append((length, "\ufffd", -10.0))
        for length, ch, weight in transitions:
            j = i + length
            value = best_score[i] + weight
            if value > best_score[j]:
                best_score[j] = value
                came_from[j] = (i, ch)
    if best_score[n] == unreachable:
        return None
    pieces: list[str] = []
    pos = n
    while pos > 0:
        step = came_from[pos]
        if step is None:  # pragma: no cover - unreachable by construction
            return None
        pieces.append(step[1])
        pos = step[0]
    repaired = "".join(reversed(pieces))
    if repaired == normalized:
        return None
    if scoring.common_cjk_count(repaired.replace("\ufffd", "")) < 2:
        return None
    return repaired


def _repair_with_loss(line: str) -> tuple[str, str | None]:
    """Repair a line that contains already-lost characters.

    First choice is byte-level reconstruction (see
    _repair_line_with_holes): exact where the file is intact, honest
    where it is not. If that cannot run, fall back to cutting the
    line into segments at each lost spot (a literal U+FFFD, or the
    锟斤拷 fingerprint of one) and repairing each segment on its own —
    but only segments whose repair is itself plausible, so a stray
    garbled character is never "repaired" into an invented one.
    Lost spots stay U+FFFD: the damage remains visible instead of
    being silently papered over.
    """
    if not _has_letter_evidence(line):
        # Symbols and a stray lost marker, but no letter-like
        # evidence of an accident: nothing here can be a repair.
        return line, None
    rebuilt = _repair_line_with_holes(line)
    if rebuilt is not None:
        return rebuilt, "utf8-as-gbk"
    normalized = line.replace(LOSS_FINGERPRINT, "\ufffd")
    segments = normalized.split("\ufffd")
    out: list[str] = []
    chain_seen: str | None = None
    for segment in segments:
        hit = _best_repair(segment, tolerant=True) if segment.strip() else None
        if hit is not None and scoring.score(hit[1]) < 1.6:
            # A short segment next to a lost character carries very
            # little evidence; a low-scoring "repair" is as likely
            # to be an invention as a recovery. Keep the segment.
            hit = None
        if hit is None:
            out.append(segment)
        else:
            chain_seen = hit[0]
            out.append(hit[1])
    if chain_seen is None:
        # Nothing around the lost spots could be repaired either;
        # keep the line exactly as it was.
        return line, None
    return "\ufffd".join(out), chain_seen


def _diagnose_text(text: str, encoding_in: str, had_bom: bool) -> Diagnosis:
    diag = Diagnosis(state="clean", encoding_in=encoding_in, text=text,
                     had_bom=had_bom)
    lines = _split_lines(text)
    diag.lines_total = len(lines)
    has_loss = "\ufffd" in text or LOSS_FINGERPRINT in text
    diag.lost_chars = text.count("\ufffd") + text.count(LOSS_FINGERPRINT)

    if not has_loss and (len(text) <= 3000 or len(lines) <= 2):
        # Whole text first for short files: a uniformly garbled file
        # is the common case. Long files go straight to per-line
        # mode — candidate generation over a whole novel is slow,
        # and real files garble line by line anyway.
        whole = _best_repair(text)
        if whole is not None:
            chain, repaired, _gain = whole
            diag.state = "mojibake"
            diag.chain = chain
            diag.text = repaired
            diag.changed = repaired != text
            diag.lines_changed = sum(
                1 for b, a in zip(lines, _split_lines(repaired)) if b != a
            )
            diag.sample_before, diag.sample_after = _first_difference(
                text, repaired)
            return diag

    # Whole-text repair did not apply (or loss markers block it). The
    # file may be mixed: some lines fine, some garbled. Work per line.
    repaired_lines: list[str] = []
    changed = 0
    chains_seen: list[str] = []
    for line in lines:
        stripped = line.strip()
        if len(stripped) < 2:
            repaired_lines.append(line)
            continue
        if "\ufffd" in line or LOSS_FINGERPRINT in line:
            fixed, chain = _repair_with_loss(line)
        else:
            hit = _best_repair(line)
            fixed, chain = (hit[1], hit[0]) if hit else (line, None)
        repaired_lines.append(fixed)
        if fixed != line:
            changed += 1
            if chain and chain not in chains_seen:
                chains_seen.append(chain)
    if changed:
        diag.state = "mojibake"
        diag.chain = "per-line: " + ", ".join(chains_seen)
        diag.text = "".join(repaired_lines)
        diag.changed = True
        diag.lines_changed = changed
        diag.sample_before, diag.sample_after = _first_difference(
            text, diag.text)
        if has_loss:
            diag.notes.append(
                f"{diag.lost_chars} character(s) were already lost "
                "before this file reached us and cannot be recovered")
        return diag

    if has_loss:
        diag.state = "damaged"
        diag.notes.append("replacement-character damage is baked in "
                          "and no repair chain explains the rest")
    elif scoring.cjk_count(text) >= 3 and scoring.score(text) < SUSPICIOUS_SCORE:
        diag.state = "uncertain"
        diag.notes.append("text scores as implausible Chinese but no "
                          "repair chain explains it")
    return diag


def _utf8_salvage(data: bytes) -> Diagnosis | None:
    """UTF-8 with a couple of ruined bytes, if that is what this is.

    The surviving text has to look like real text on its own: the
    average score cannot be the test, because plain English tops
    out at 1.0 and a single lost character would drag any English
    file under the bar. Score the survivors, count the holes.
    """
    salvaged = data.decode("utf-8", errors="replace")
    lost = salvaged.count("\ufffd")
    survivors = salvaged.replace("\ufffd", "")
    if lost == 0 or lost > 2 or len(survivors.strip()) < 10:
        return None
    if scoring.score(survivors) < 0.9:
        return None
    return Diagnosis(state="damaged", encoding_in="utf-8",
                     text=salvaged, lost_chars=lost,
                     notes=["a few bytes are not valid UTF-8; the "
                            "characters they belonged to are lost"])


def _diagnose_legacy(data: bytes) -> Diagnosis:
    """Bytes are not valid UTF-8: try the legacy Chinese encodings."""
    attempts: list[tuple[str, str, float]] = []
    for enc in ("gb18030", "big5"):
        try:
            text = data.decode(enc)
        except UnicodeDecodeError:
            continue
        attempts.append((enc, text, scoring.score(text)))
    if not attempts:
        # One more chance: GB18030 with a couple of ruined bytes.
        salvaged = data.decode("gb18030", errors="replace")
        if salvaged.count("\ufffd") <= 2 and scoring.score(salvaged) >= 1.0 \
                and scoring.cjk_count(salvaged) >= 2:
            return Diagnosis(state="legacy", encoding_in="gb18030",
                             chain="transcode-gb18030", text=salvaged,
                             changed=True,
                             lost_chars=salvaged.count("\ufffd"),
                             notes=["a few bytes did not decode; the "
                                    "characters they belonged to are lost"])
        # A UTF-8 file with one 0xFF byte lands here too: neither
        # legacy codec decodes it, but it is not unreadable either.
        utf8 = _utf8_salvage(data)
        if utf8 is not None:
            return utf8
        return Diagnosis(state="damaged", encoding_in="unknown",
                         notes=["not valid UTF-8, GB18030 or Big5"])
    attempts.sort(key=lambda item: item[2], reverse=True)
    enc, text, best_score = attempts[0]
    runner_up = attempts[1][2] if len(attempts) > 1 else 0.0
    if best_score >= MIN_REPAIR_SCORE and best_score - runner_up >= 0.3 \
            and scoring.cjk_count(text) >= 2:
        diag = Diagnosis(state="legacy", encoding_in=enc,
                         chain=f"transcode-{enc}", text=text, changed=True)
        diag.sample_after = next(
            (ln.strip()[:60] for ln in _split_lines(text) if ln.strip()), "")
        return diag
    # Maybe it is UTF-8 with a few ruined bytes.
    utf8 = _utf8_salvage(data)
    if utf8 is not None:
        return utf8
    salvaged = data.decode("utf-8", errors="replace")
    return Diagnosis(state="uncertain", encoding_in="unknown",
                     text=salvaged,
                     notes=["not valid UTF-8, and no legacy encoding "
                            "explains the bytes confidently"])


def diagnose(data: bytes) -> Diagnosis:
    """Diagnose raw file bytes. Raises BinaryFileError for binaries."""
    if not data:
        return Diagnosis(state="clean", encoding_in="utf-8", text="")
    if data.startswith(b"\xff\xfe") or data.startswith(b"\xfe\xff"):
        try:
            text = data.decode("utf-16")
        except UnicodeDecodeError:
            return Diagnosis(state="damaged", encoding_in="utf-16",
                             notes=["UTF-16 byte order mark but the "
                                    "content does not decode"])
        diag = _diagnose_text(text, "utf-16", had_bom=True)
        if diag.state == "clean":
            diag.state = "legacy"
            diag.chain = "transcode-utf-16"
            diag.changed = True
        return diag
    if _looks_binary(data):
        raise BinaryFileError("binary data")
    had_bom = data.startswith(b"\xef\xbb\xbf")
    try:
        text = data.decode("utf-8-sig" if had_bom else "utf-8")
    except UnicodeDecodeError:
        return _diagnose_legacy(data)
    return _diagnose_text(text, "utf-8-sig" if had_bom else "utf-8", had_bom)


def repair_bytes(data: bytes) -> tuple[bytes, Diagnosis]:
    """Return (UTF-8 bytes of the repaired text, diagnosis).

    Only mojibake and legacy diagnoses change anything; for clean,
    uncertain and damaged inputs the decoded text is returned as-is
    (re-encoded as UTF-8). Callers should check ``diag.changed``
    before writing anything.

    BOM policy: byte-faithful in, byte-faithful out. If the input
    carries a byte order mark, the output keeps one — a UTF-8 BOM
    is preserved whether or not anything was repaired (the text
    is still UTF-8, so the mark still means the same thing), and
    a UTF-16 input transcoded to UTF-8 gets a UTF-8 BOM. The CLI
    writes exactly what this function returns, so the two agree.
    """
    diag = diagnose(data)
    out = diag.text.encode("utf-8")
    if diag.had_bom:
        out = b"\xef\xbb\xbf" + out
    return out, diag
