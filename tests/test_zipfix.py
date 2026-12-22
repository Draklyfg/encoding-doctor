"""zipfix tests: GBK-named archives, extraction safety, rewriting.

Python's zipfile cannot *write* a legacy GBK-named archive (it
always sets the UTF-8 flag), so the archives here are packed by
hand: stored entries, raw name bytes, no UTF-8 flag — exactly what
a Chinese Windows zip tool produces.
"""

from __future__ import annotations

import struct
import zipfile
import zlib
from pathlib import Path

import pytest

from encoding_doctor.cli import main
from encoding_doctor.zipfix import (
    extract_archive,
    inspect_archive,
    repair_name,
    rewrite_archive,
    sanitize_relative,
)


def make_legacy_zip(path: Path, entries: dict[bytes, bytes]) -> Path:
    body = bytearray()
    central = bytearray()
    for name_bytes, data in entries.items():
        crc = zlib.crc32(data)
        offset = len(body)
        body += struct.pack(
            "<IHHHHHIIIHH",
            0x04034B50, 20, 0, 0, 0, 0,
            crc, len(data), len(data), len(name_bytes), 0,
        )
        body += name_bytes
        body += data
        central += struct.pack(
            "<IHHHHHHIIIHHHHHII",
            0x02014B50, 20, 20, 0, 0, 0, 0,
            crc, len(data), len(data), len(name_bytes),
            0, 0, 0, 0, 0, offset,
        )
        central += name_bytes
    end = struct.pack(
        "<IHHHHIIH",
        0x06054B50, 0, 0, len(entries), len(entries),
        len(central), len(body), 0,
    )
    path.write_bytes(bytes(body) + bytes(central) + end)
    return path


def gbk_zip(tmp_path: Path) -> Path:
    return make_legacy_zip(tmp_path / "legacy.zip", {
        "小说第一章.txt".encode("gb18030"): "第一章的内容".encode("utf-8"),
        "图片/风景.jpg".encode("gb18030"): b"\xff\xd8jpeg",
        b"plain.txt": b"ascii content",
    })


def test_repair_name_detects_gbk_garbage():
    shown = "小说.txt".encode("gb18030").decode("cp437")
    assert repair_name(shown, 0) == "小说.txt"


def test_repair_name_leaves_flagged_and_ascii_alone():
    assert repair_name("小说.txt", 0x800) is None
    assert repair_name("plain.txt", 0) is None
    assert repair_name("café.txt", 0) is None


def test_inspect_finds_the_garbled_names(tmp_path):
    entries = inspect_archive(gbk_zip(tmp_path))
    repaired = {e.final_name for e in entries}
    assert "小说第一章.txt" in repaired
    assert "图片/风景.jpg" in repaired
    assert "plain.txt" in repaired
    assert sum(1 for e in entries if e.repaired_name is not None) == 2


def test_extract_uses_repaired_names_and_keeps_bytes(tmp_path):
    archive = gbk_zip(tmp_path)
    dest = tmp_path / "out"
    written = extract_archive(archive, dest)
    assert (dest / "小说第一章.txt").read_bytes() == "第一章的内容".encode("utf-8")
    assert (dest / "图片" / "风景.jpg").read_bytes() == b"\xff\xd8jpeg"
    assert (dest / "plain.txt").read_bytes() == b"ascii content"
    assert len(written) == 3


def test_rewrite_produces_utf8_flagged_copy(tmp_path):
    archive = gbk_zip(tmp_path)
    out = tmp_path / "fixed.zip"
    assert rewrite_archive(archive, out) == 2
    with zipfile.ZipFile(out) as z:
        names = set(z.namelist())
        assert "小说第一章.txt" in names
        assert "图片/风景.jpg" in names
        for info in z.infolist():
            if any(ord(c) > 127 for c in info.filename):
                assert info.flag_bits & 0x800
        assert z.read("小说第一章.txt") == "第一章的内容".encode("utf-8")
    # The original archive is untouched.
    with zipfile.ZipFile(archive) as z:
        assert "小说第一章.txt" not in z.namelist()


def test_sanitize_relative_blocks_traversal():
    assert sanitize_relative("../../evil.txt") == "evil.txt"
    assert sanitize_relative("/etc/passwd") == "etc/passwd"
    assert sanitize_relative("..\\..\\win.txt") == "win.txt"
    assert sanitize_relative("C:/boot.ini") == "boot.ini"
    assert sanitize_relative("a/b/../c.txt") == "a/b/c.txt"
    assert sanitize_relative("../..") == "unnamed"


def test_sanitize_relative_strips_drive_prefixes():
    # Drive-relative components: the prefix is stripped wherever
    # it appears, and what remains is judged on its own.
    assert sanitize_relative("D:escape.txt") == "escape.txt"
    assert sanitize_relative("c:file.txt") == "file.txt"
    assert sanitize_relative("C:") == "unnamed"
    assert sanitize_relative("a/Z:../b.txt") == "a/b.txt"
    assert sanitize_relative("Z:..") == "unnamed"
    assert sanitize_relative("d:/abs/path.txt") == "abs/path.txt"
    # A colon that does not lead the component is not a drive prefix.
    assert sanitize_relative("ab:cd.txt") == "ab:cd.txt"


def test_extract_refuses_symlink_escape(tmp_path):
    # A symlink already sitting in the destination must not be
    # able to redirect a write outside it.
    outside = tmp_path / "outside"
    outside.mkdir()
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "link").symlink_to(outside, target_is_directory=True)
    archive = make_legacy_zip(tmp_path / "link.zip", {
        b"link/pwned.txt": b"pwned",
        b"link/deep/nested.txt": b"pwned2",
        b"link/sub/": b"",
        b"plain.txt": b"fine",
    })
    skipped: list[str] = []
    written = extract_archive(archive, dest, skipped)
    assert not (outside / "pwned.txt").exists()
    assert not (outside / "deep").exists()
    assert not (outside / "sub").exists()
    assert skipped == ["link/pwned.txt", "link/deep/nested.txt", "link/sub/"]
    assert [name for name, _ in written] == ["plain.txt"]
    assert (dest / "plain.txt").read_bytes() == b"fine"


def test_extract_allows_symlink_that_stays_inside(tmp_path):
    dest = tmp_path / "dest"
    real = dest / "real"
    real.mkdir(parents=True)
    (dest / "alias").symlink_to(real, target_is_directory=True)
    archive = make_legacy_zip(tmp_path / "in.zip", {b"alias/ok.txt": b"ok"})
    written = extract_archive(archive, dest)
    assert (real / "ok.txt").read_bytes() == b"ok"
    assert len(written) == 1


def test_extract_backslash_directory_entries(tmp_path):
    # Windows-made archives may end directory names in a backslash;
    # the entry is a folder, not a file, and children land inside it.
    archive = make_legacy_zip(tmp_path / "win.zip", {
        b"folder\\": b"",
        b"folder\\child.txt": b"hi",
        b"folder\\sub\\deep.txt": b"deep",
    })
    dest = tmp_path / "out"
    written = extract_archive(archive, dest)
    assert (dest / "folder").is_dir()
    assert (dest / "folder" / "child.txt").read_bytes() == b"hi"
    assert (dest / "folder" / "sub" / "deep.txt").read_bytes() == b"deep"
    assert len(written) == 2


def test_extract_cannot_escape_destination(tmp_path):
    archive = make_legacy_zip(tmp_path / "evil.zip", {
        b"../../evil.txt": b"pwned",
        b"/abs.txt": b"pwned2",
        "子目录/../../evil2.txt".encode("gb18030"): b"pwned3",
    })
    dest = tmp_path / "safe"
    extract_archive(archive, dest)
    assert (dest / "evil.txt").read_bytes() == b"pwned"
    assert (dest / "abs.txt").read_bytes() == b"pwned2"
    assert not (tmp_path / "evil.txt").exists()
    assert not (tmp_path.parent / "evil.txt").exists()
    for written in dest.rglob("*"):
        assert dest in written.parents or written == dest


def test_cli_list_fix_extract_rewrite(tmp_path, capsys):
    archive = gbk_zip(tmp_path)
    assert main(["zipfix", str(archive)]) == 1
    out = capsys.readouterr().out
    assert "小说第一章.txt" in out
    dest = tmp_path / "unpacked"
    assert main(["zipfix", str(archive), "--extract", str(dest)]) == 0
    assert (dest / "小说第一章.txt").exists()
    fixed = tmp_path / "fixed.zip"
    assert main(["zipfix", str(archive), "--rewrite", str(fixed)]) == 0
    assert fixed.exists()
    assert main(["zipfix", str(fixed)]) == 0  # nothing left to repair


def test_cli_clean_zip_exits_zero(tmp_path, capsys):
    clean = tmp_path / "clean.zip"
    with zipfile.ZipFile(clean, "w") as z:
        z.writestr("小说.txt", "内容")
        z.writestr("notes.txt", "text")
    assert main(["zipfix", str(clean)]) == 0


def test_cli_not_a_zip(tmp_path, capsys):
    bogus = tmp_path / "bogus.zip"
    bogus.write_bytes(b"this is not a zip file at all")
    assert main(["zipfix", str(bogus)]) == 2
    assert "Traceback" not in capsys.readouterr().err


def test_cli_extract_dest_is_a_file(tmp_path, capsys):
    archive = gbk_zip(tmp_path)
    dest = tmp_path / "afile"
    dest.write_bytes(b"keep me")
    assert main(["zipfix", str(archive), "--extract", str(dest)]) == 2
    captured = capsys.readouterr()
    assert "Traceback" not in captured.err
    assert captured.err != ""
    assert dest.read_bytes() == b"keep me"


def test_cli_extract_reports_symlink_skips(tmp_path, capsys):
    outside = tmp_path / "outside"
    outside.mkdir()
    dest = tmp_path / "dest"
    dest.mkdir()
    (dest / "link").symlink_to(outside, target_is_directory=True)
    archive = make_legacy_zip(tmp_path / "link.zip",
                              {b"link/pwned.txt": b"x"})
    assert main(["zipfix", str(archive), "--extract", str(dest)]) == 0
    captured = capsys.readouterr()
    assert "skipped" in captured.err
    assert "pwned.txt" in captured.err
    assert not (outside / "pwned.txt").exists()


def test_cli_rewrite_refuses_to_clobber(tmp_path, capsys):
    archive = gbk_zip(tmp_path)
    existing = tmp_path / "existing.zip"
    existing.write_bytes(b"keep me")
    assert main(["zipfix", str(archive), "--rewrite", str(existing)]) == 2
    assert existing.read_bytes() == b"keep me"
    assert main(["zipfix", str(archive), "--rewrite", str(archive)]) == 2


def test_repair_name_leaves_cp437_european_names_alone():
    # ñ is byte 0xA4 in cp437; paired with the next letter it forms a
    # common Chinese character, but one ideograph in a Latin word is
    # an accident, not mojibake.
    for name in ("señor.txt", "piñata.txt", "jalapeño.txt"):
        assert repair_name(name, 0) is None
    shown = "书.txt".encode("gbk").decode("cp437")
    assert repair_name(shown, 0) == "书.txt"


def test_unsupported_compression_is_a_plain_error(tmp_path, capsys):
    # Hand-pack one entry claiming PPMd (method 98), which zipfile
    # cannot read: extraction must fail plainly, not traceback.
    name = b"a.txt"
    data = b"junk"
    crc = zlib.crc32(b"hello")
    local = struct.pack("<IHHHHHIIIHH", 0x04034B50, 20, 0, 98, 0, 0,
                        crc, len(data), 5, len(name), 0) + name + data
    central = struct.pack(
        "<IHHHHHHIIIHHHHHII", 0x02014B50, 20, 20, 0, 98, 0, 0,
        crc, len(data), 5, len(name), 0, 0, 0, 0, 0, 0) + name
    end = struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, 1, 1,
                      len(central), len(local), 0)
    archive = tmp_path / "ppmd.zip"
    archive.write_bytes(local + central + end)
    dest = tmp_path / "out"
    rc = main(["zipfix", str(archive), "--extract", str(dest)])
    assert rc == 2
    err = capsys.readouterr().err
    assert "cannot read" in err
    assert "Traceback" not in err
