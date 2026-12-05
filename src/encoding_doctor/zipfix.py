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
inside the target folder, never outside it.
"""

from __future__ import annotations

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


def sanitize_relative(name: str) -> str:
    """Turn an entry name into a safe relative path.

    Backslashes count as separators too (Windows-made archives use
    them). Absolute paths, drive letters and .. components are
    dropped; a name that leaves nothing behind becomes 'unnamed'.
    """
    parts = []
    for part in name.replace("\\", "/").split("/"):
        if part in ("", ".", ".."):
            continue
        if len(part) == 2 and part[1] == ":" and part[0].isalpha():
            continue  # drive letter
        parts.append(part)
    return "/".join(parts) if parts else "unnamed"


def extract_archive(path: Path, dest: Path) -> list[tuple[str, Path]]:
    """Extract with repaired names. Returns (entry name, written path).

    Directory entries create folders; file contents are copied
    byte for byte. Every written path is inside ``dest``.
    """
    entries = inspect_archive(path)
    dest.mkdir(parents=True, exist_ok=True)
    written: list[tuple[str, Path]] = []
    with zipfile.ZipFile(path) as archive:
        for entry in entries:
            relative = sanitize_relative(entry.final_name)
            target = dest / relative
            if entry.info.is_dir() or entry.final_name.endswith("/"):
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(archive.read(entry.info))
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
            if entry.info.is_dir() or entry.final_name.endswith("/"):
                if not info.filename.endswith("/"):
                    info.filename += "/"
                dst.writestr(info, b"")
            else:
                dst.writestr(info, src.read(entry.info))
    return changed
