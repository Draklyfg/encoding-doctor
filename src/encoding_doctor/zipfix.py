"""Repair garbled file names inside zip archives.

Zips made on Chinese Windows systems usually store entry names as
GBK bytes *without* the UTF-8 flag. Readers that follow the spec
then decode those bytes as cp437, and a name like 小说.txt comes out
as the familiar garbage. Python's zipfile surfaces exactly that
garbage, which makes the accident easy to reverse: re-encode the
surfaced name as cp437 to get the original bytes back, then decode
them as GB18030.

Extracting also sanitizes every path: an archive is untrusted
input, and entries named ../../evil or /etc/passwd must land
inside the target folder, never outside it. Sanitizing the name
is not enough on its own — a symlink already sitting in the
target folder could still redirect a write — so extraction
resolves every target and checks it against the resolved
destination before writing anything.
"""

from __future__ import annotations

import re
import shutil
import zipfile
from dataclasses import dataclass
from pathlib import Path

from . import scoring


@dataclass
class EntryName:
    info: zipfile.ZipInfo
    shown_name: str  # the name as readers surface it (may be garbage)
    repaired_name: str | None  # None: the name is fine as it is

    @property
    def final_name(self) -> str:
        return self.repaired_name if self.repaired_name is not None \
            else self.shown_name


def repair_name(shown_name: str, flag_bits: int) -> str | None:
    """Return the repaired entry name, or None if it is not garbled.

    Only unflagged names can be GBK bytes in disguise; a name with
    the UTF-8 flag set is decoded by zipfile already.
    """
    if flag_bits & 0x800:
        return None
    try:
        raw = shown_name.encode("cp437")
    except UnicodeEncodeError:
        return None
    if all(byte < 0x80 for byte in raw):
        return None  # plain ASCII: nothing to repair
    best: tuple[str, float] | None = None
    for enc in ("gb18030", "big5"):
        try:
            decoded = raw.decode(enc)
        except UnicodeDecodeError:
            continue
        if decoded == shown_name:
            continue
        if scoring.cjk_count(decoded) < 1:
            continue
        if scoring.cjk_count(decoded) == 1:
            # One ideograph is weak evidence: a cp437 name like
            # "señor.txt" (ñ is byte 0xA4, which pairs with the
            # following "o" into a perfectly common character)
            # decodes to "se寸r.txt" and scores well on its ASCII.
            # A real one-character Chinese name has little Latin
            # text around it in the stem; a European name is mostly
            # Latin letters with one accident in the middle.
            stem = decoded.rsplit(".", 1)[0] if "." in decoded else decoded
            latin = sum(1 for ch in stem if ch.isascii() and ch.isalpha())
            if latin > 2:
                continue
        if any(ord(ch) < 0x20 for ch in decoded):
            continue
        value = scoring.score(decoded)
        if best is None or value > best[1]:
            best = (decoded, value)
    if best is None or best[1] < 1.0:
        return None
    return best[0]


def inspect_archive(path: Path) -> list[EntryName]:
    """List every entry with its repaired name (or None)."""
    entries = []
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            entries.append(EntryName(
                info=info,
                shown_name=info.filename,
                repaired_name=repair_name(info.filename, info.flag_bits),
            ))
    return entries


_DRIVE_PREFIX = re.compile(r"^[A-Za-z]:")


def sanitize_relative(name: str) -> str:
    """Turn an entry name into a safe relative path.

    Backslashes count as separators too (Windows-made archives use
    them). Absolute paths and .. components are dropped. A drive
    prefix is stripped from any component that carries one, and
    the rest of the component is then judged on its own:
    ``D:escape.txt`` becomes ``escape.txt``, a bare ``C:`` drops
    away, and ``Z:..`` is dropped like a plain ``..``. A name that
    leaves nothing behind becomes 'unnamed'.
    """
    parts = []
    for part in name.replace("\\", "/").split("/"):
        if _DRIVE_PREFIX.match(part):
            part = part[2:]
        if part in ("", ".", ".."):
            continue
        parts.append(part)
    return "/".join(parts) if parts else "unnamed"


def _is_dir_entry(entry: EntryName) -> bool:
    """Is this entry a directory?

    Windows-made archives may end a directory name in a backslash
    instead of a slash, which ``ZipInfo.is_dir`` does not catch;
    normalize separators before deciding.
    """
    if entry.info.is_dir():
        return True
    return entry.final_name.replace("\\", "/").endswith("/")


def _is_within(path: Path, root: Path) -> bool:
    return path == root or root in path.parents


def extract_archive(
    path: Path,
    dest: Path,
    skipped: list[str] | None = None,
) -> list[tuple[str, Path]]:
    """Extract with repaired names. Returns (entry name, written path).

    Directory entries create folders; file contents are copied
    byte for byte. Every written path is inside ``dest``: each
    target is resolved before anything is created or written,
    so a symlink already sitting in ``dest`` cannot redirect a
    write outside it (and parent folders are only ever created
    along the resolved, contained path). An entry whose resolved
    target would escape is skipped; pass a list as ``skipped``
    to collect the names of the entries that were refused.
    """
    entries = inspect_archive(path)
    dest.mkdir(parents=True, exist_ok=True)
    root = dest.resolve()
    written: list[tuple[str, Path]] = []
    with zipfile.ZipFile(path) as archive:
        for entry in entries:
            relative = sanitize_relative(entry.final_name)
            target = (dest / relative).resolve()
            if not _is_within(target, root):
                if skipped is not None:
                    skipped.append(entry.final_name)
                continue
            if _is_dir_entry(entry):
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            # Streamed, not read whole: a small archive can expand
            # to gigabytes, and holding one entry in memory to
            # write it back out is how that becomes a crash.
            with archive.open(entry.info) as src, \
                    target.open("wb") as dst:
                shutil.copyfileobj(src, dst)
            written.append((entry.final_name, target))
    return written


def rewrite_archive(path: Path, out_path: Path) -> int:
    """Write a copy whose entry names are repaired and UTF-8-flagged.

    File contents are copied byte for byte; each entry keeps its
    compression method and timestamp. Archive comments and extra
    fields are not carried over. Returns the number of names that
    changed.
    """
    entries = inspect_archive(path)
    changed = sum(1 for e in entries if e.repaired_name is not None)
    with zipfile.ZipFile(path) as src, \
            zipfile.ZipFile(out_path, "w") as dst:
        for entry in entries:
            info = zipfile.ZipInfo(entry.final_name,
                                   date_time=entry.info.date_time)
            info.compress_type = entry.info.compress_type
            info.external_attr = entry.info.external_attr
            if _is_dir_entry(entry):
                info.filename = \
                    entry.final_name.replace("\\", "/").rstrip("/") + "/"
                dst.writestr(info, b"")
            else:
                with src.open(entry.info) as fin, \
                        dst.open(info, "w") as fout:
                    shutil.copyfileobj(fin, fout)
    return changed
