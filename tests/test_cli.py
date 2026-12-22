"""CLI tests: exit codes, output files, backups, plain errors."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

from encoding_doctor.cli import main

from .corpus import tolerant_garble

CLEAN = "今天天气很好，我们出去走走，顺便买点东西。\n"
GARBLED = tolerant_garble(CLEAN, "gb18030")


def _write(tmp_path: Path, name: str, data: bytes) -> Path:
    path = tmp_path / name
    path.write_bytes(data)
    return path


def test_check_clean_exits_zero(tmp_path, capsys):
    path = _write(tmp_path, "ok.txt", CLEAN.encode("utf-8"))
    assert main(["check", str(path)]) == 0
    assert "OK" in capsys.readouterr().out


def test_check_garbled_exits_one_and_writes_nothing(tmp_path, capsys):
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    assert main(["check", str(path)]) == 1
    out = capsys.readouterr().out
    assert "garbled" in out
    assert not (tmp_path / "bad.fixed.txt").exists()


def test_check_missing_file(tmp_path, capsys):
    assert main(["check", str(tmp_path / "nope.txt")]) == 2
    assert "no such file" in capsys.readouterr().err


def test_check_binary_refused_plainly(tmp_path, capsys):
    path = _write(tmp_path, "app.exe", b"MZ\x00\x01\x02binary\x00data")
    assert main(["check", str(path)]) == 2
    err = capsys.readouterr().err
    assert "binary" in err
    assert "Traceback" not in err


def test_check_undecodable_refused_plainly(tmp_path, capsys):
    path = _write(tmp_path, "rand.dat", bytes(range(0x80, 0xC0)) * 2)
    assert main(["check", str(path)]) == 2
    assert "Traceback" not in capsys.readouterr().err


def test_fix_writes_fixed_copy_and_keeps_original(tmp_path, capsys):
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    assert main(["fix", str(path)]) == 0
    fixed = tmp_path / "bad.fixed.txt"
    assert fixed.exists()
    assert path.read_bytes() == GARBLED.encode("utf-8")
    # Survivors come back exactly; nothing is invented.
    repaired = fixed.read_bytes().decode("utf-8")
    assert "走走" in repaired and "顺便" in repaired


def test_fix_clean_writes_nothing(tmp_path, capsys):
    path = _write(tmp_path, "ok.txt", CLEAN.encode("utf-8"))
    assert main(["fix", str(path)]) == 0
    assert not (tmp_path / "ok.fixed.txt").exists()


@pytest.mark.parametrize("symbols", ["＃←", "☆※～△", "℃～→％"])
def test_symbol_only_file_is_clean(tmp_path, capsys, symbols):
    # Regression: symbol-only strings were "repaired" into Chinese
    # characters. check must call them fine and fix must not write.
    path = _write(tmp_path, "sym.txt", symbols.encode("utf-8"))
    assert main(["check", str(path)]) == 0
    assert "OK" in capsys.readouterr().out
    assert main(["fix", str(path)]) == 0
    assert not (tmp_path / "sym.fixed.txt").exists()
    assert path.read_bytes() == symbols.encode("utf-8")


def test_fix_refuses_to_overwrite_without_force(tmp_path, capsys):
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    _write(tmp_path, "bad.fixed.txt", b"previous work")
    assert main(["fix", str(path)]) == 2
    assert (tmp_path / "bad.fixed.txt").read_bytes() == b"previous work"
    assert main(["fix", "--force", str(path)]) == 0
    assert (tmp_path / "bad.fixed.txt").read_bytes() != b"previous work"


def test_fix_in_place_makes_numbered_backups(tmp_path, capsys):
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    assert main(["fix", "--in-place", str(path)]) == 0
    assert (tmp_path / "bad.txt.bak").read_bytes() == GARBLED.encode("utf-8")
    assert "走走" in path.read_bytes().decode("utf-8")
    # Garble it again and fix again: the first backup must survive.
    path.write_bytes(GARBLED.encode("utf-8"))
    assert main(["fix", "--in-place", str(path)]) == 0
    assert (tmp_path / "bad.txt.bak").read_bytes() == GARBLED.encode("utf-8")
    assert (tmp_path / "bad.txt.bak1").read_bytes() == GARBLED.encode("utf-8")


def test_fix_output_path(tmp_path, capsys):
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    out = tmp_path / "elsewhere.txt"
    assert main(["fix", "-o", str(out), str(path)]) == 0
    assert "走走" in out.read_bytes().decode("utf-8")


def test_fix_output_same_as_input_refused(tmp_path, capsys):
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    assert main(["fix", "-o", str(path), str(path)]) == 2


def test_chinese_messages(tmp_path, capsys):
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    assert main(["check", "--lang", "zh", str(path)]) == 1
    assert "乱码" in capsys.readouterr().out


def test_lang_after_subcommand(tmp_path, capsys):
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    assert main(["check", str(path), "--lang", "zh"]) == 1
    assert "乱码" in capsys.readouterr().out


def test_stdin_stdout_round_trip():
    proc = subprocess.run(
        [sys.executable, "-m", "encoding_doctor", "fix", "-"],
        input=GARBLED.encode("utf-8"), capture_output=True, timeout=60)
    assert proc.returncode == 0
    assert "走走".encode("utf-8") in proc.stdout
    assert b"Traceback" not in proc.stderr


def test_stdin_check():
    proc = subprocess.run(
        [sys.executable, "-m", "encoding_doctor", "check", "-"],
        input=CLEAN.encode("utf-8"), capture_output=True, timeout=60)
    assert proc.returncode == 0


def test_no_args_is_a_usage_error():
    proc = subprocess.run(
        [sys.executable, "-m", "encoding_doctor"],
        capture_output=True, timeout=60)
    assert proc.returncode == 2
    assert b"Traceback" not in proc.stderr


# -- regressions: stdin purity, links, permissions --------------------

def test_stdin_clean_passes_through_unchanged():
    proc = subprocess.run(
        [sys.executable, "-m", "encoding_doctor", "fix", "-"],
        input=CLEAN.encode("utf-8"), capture_output=True, timeout=60)
    assert proc.returncode == 0
    assert proc.stdout == CLEAN.encode("utf-8")


def test_stdin_report_stays_off_stdout():
    proc = subprocess.run(
        [sys.executable, "-m", "encoding_doctor", "fix", "-"],
        input=GARBLED.encode("utf-8"), capture_output=True, timeout=60)
    assert proc.returncode == 0
    out = proc.stdout.decode("utf-8")
    assert "走走" in out
    assert "garbled" not in out and "before:" not in out
    assert proc.stderr  # the report went here instead


def test_dangling_backup_symlink_is_not_followed(tmp_path, capsys):
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    outside = tmp_path / "outside.txt"
    (tmp_path / "bad.txt.bak").symlink_to(outside)
    assert main(["fix", str(path), "--in-place"]) == 0
    assert not outside.exists()
    assert (tmp_path / "bad.txt.bak1").exists()


def test_dangling_output_symlink_is_refused(tmp_path, capsys):
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    outside = tmp_path / "outside.txt"
    link = tmp_path / "out.txt"
    link.symlink_to(outside)
    assert main(["fix", str(path), "-o", str(link)]) == 2
    assert not outside.exists()


def test_hard_link_output_is_refused(tmp_path, capsys):
    import os
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    alias = tmp_path / "alias.txt"
    os.link(path, alias)
    assert main(["fix", str(path), "-o", str(alias)]) == 2
    assert path.read_bytes() == GARBLED.encode("utf-8")


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
def test_private_file_permissions_are_kept(tmp_path, capsys):
    import stat
    path = _write(tmp_path, "bad.txt", GARBLED.encode("utf-8"))
    path.chmod(0o600)
    assert main(["fix", str(path)]) == 0
    fixed = tmp_path / "bad.fixed.txt"
    assert stat.S_IMODE(fixed.stat().st_mode) == 0o600
    assert main(["fix", str(path), "--in-place"]) == 0
    assert stat.S_IMODE((tmp_path / "bad.txt.bak").stat().st_mode) == 0o600


def test_broken_pipe_is_quiet():
    big = (GARBLED * 4000).encode("utf-8")
    proc = subprocess.Popen(
        [sys.executable, "-m", "encoding_doctor", "fix", "-"],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE)
    proc.stdout.close()
    _, err = proc.communicate(input=big, timeout=60)
    assert b"Traceback" not in err
    assert proc.returncode in (0, 1)
