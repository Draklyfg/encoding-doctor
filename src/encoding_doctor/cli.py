"""Command-line interface for encoding-doctor.

Three subcommands: ``check`` (report only), ``fix`` (write a
repaired copy) and ``zipfix`` (repair garbled file names inside a
zip archive). Messages are plain language and bilingual: English by
default, Chinese with --lang zh (or a Chinese locale /
ENCODING_DOCTOR_LANG). Expected failures — missing file, binary
input, an output that would overwrite something — get a message
saying what happened and what to do next, never a traceback.
"""

from __future__ import annotations

import argparse
import os
import stat
import sys
from pathlib import Path

from . import __version__
from .core import BinaryFileError, Diagnosis, diagnose, repair_bytes

# What each accident means, in words a non-programmer can follow.
# Keys are the chain labels from chains.py / core.py; depth-2 chains
# join two labels with " + " and are explained step by step.
CHAIN_INFO = {
    "en": {
        "utf8-as-gbk": "UTF-8 text was opened and re-saved as GBK",
        "utf8-as-gb18030": "UTF-8 text was opened and re-saved as GB18030",
        "utf8-as-big5": "UTF-8 text was opened and re-saved as Big5",
        "utf8-as-cp1252": "UTF-8 text was opened and re-saved as Windows-1252",
        "utf8-as-latin1": "UTF-8 text was opened and re-saved as Latin-1",
        "gbk-as-latin1": "GBK text was opened and re-saved as Latin-1",
        "gbk-as-cp1252": "GBK text was opened and re-saved as Windows-1252",
        "big5-as-latin1": "Big5 text was opened and re-saved as Latin-1",
        "big5-as-cp1252": "Big5 text was opened and re-saved as Windows-1252",
        "gbk-as-big5": "GBK text was opened and re-saved as Big5",
        "big5-as-gbk": "Big5 text was opened and re-saved as GBK",
        "transcode-gb18030": "the file is written in GB18030, not UTF-8",
        "transcode-big5": "the file is written in Big5, not UTF-8",
        "transcode-utf-16": "the file is written in UTF-16, not UTF-8",
        "then": ", and then ",
        "per-line": "repaired line by line: ",
    },
    "zh": {
        "utf8-as-gbk": "UTF-8 文本被当成 GBK 打开并重新保存",
        "utf8-as-gb18030": "UTF-8 文本被当成 GB18030 打开并重新保存",
        "utf8-as-big5": "UTF-8 文本被当成 Big5 打开并重新保存",
        "utf8-as-cp1252": "UTF-8 文本被当成 Windows-1252 打开并重新保存",
        "utf8-as-latin1": "UTF-8 文本被当成 Latin-1 打开并重新保存",
        "gbk-as-latin1": "GBK 文本被当成 Latin-1 打开并重新保存",
        "gbk-as-cp1252": "GBK 文本被当成 Windows-1252 打开并重新保存",
        "big5-as-latin1": "Big5 文本被当成 Latin-1 打开并重新保存",
        "big5-as-cp1252": "Big5 文本被当成 Windows-1252 打开并重新保存",
        "gbk-as-big5": "GBK 文本被当成 Big5 打开并重新保存",
        "big5-as-gbk": "Big5 文本被当成 GBK 打开并重新保存",
        "transcode-gb18030": "文件本身是 GB18030 编码，不是 UTF-8",
        "transcode-big5": "文件本身是 Big5 编码，不是 UTF-8",
        "transcode-utf-16": "文件本身是 UTF-16 编码，不是 UTF-8",
        "then": "，然后",
        "per-line": "逐行修复：",
    },
}

MESSAGES = {
    "en": {
        "no_such_file": "error: no such file: {path}",
        "read_failed": "error: could not read {path}: {reason}",
        "write_failed": "error: could not write {path}: {reason}",
        "is_binary": (
            "error: {path} looks like a binary file, not text — it "
            "contains NUL bytes. encoding-doctor only repairs text "
            "files (subtitles, .txt, .csv, ...). Nothing was written."
        ),
        "stdin_binary": (
            "error: the input looks like binary data, not text. "
            "Nothing was written."
        ),
        "unreadable": (
            "error: {path} could not be read as text in UTF-8, "
            "GB18030 or Big5. It may be a binary file, or written in "
            "an encoding this tool does not handle. Nothing was "
            "written."
        ),
        "unreadable_stdin": (
            "error: the input could not be read as text in UTF-8, "
            "GB18030 or Big5. Nothing was written."
        ),
        "state_clean": "{name}: OK — no garbled text found.",
        "state_mojibake": "{name}: garbled text found — {cause}.",
        "state_legacy": "{name}: not garbled, but {cause}. Most tools expect UTF-8.",
        "state_damaged": (
            "{name}: partly damaged — {lost} character(s) were already "
            "lost before this file reached you and cannot be recovered."
        ),
        "state_uncertain": (
            "{name}: this file looks suspicious, but no confident "
            "repair was found. It was left exactly as it is."
        ),
        "caused_by": "what happened: {cause}",
        "lines_changed": "lines changed: {changed} of {total}",
        "before": "before: {sample}",
        "after": " after: {sample}",
        "damaged_note": (
            "the readable parts can still be repaired; the lost "
            "characters stay marked as � in the output."
        ),
        "content_starts": "content starts with: {sample}",
        "check_only": "this was a check only — nothing was written. Run 'fix' to repair it.",
        "already_fine": "{name}: nothing to fix — the file is fine as it is.",
        "uncertain_no_fix": (
            "{name}: no confident repair was found, so nothing was "
            "written. The file was left exactly as it is."
        ),
        "wrote": "wrote {path}",
        "wrote_stdout": "repaired text written to standard output",
        "backup": "original backed up to {path}",
        "output_exists": (
            "error: {path} already exists and was not overwritten. "
            "Move it away, choose another name with --output, or add "
            "--force if replacing it is really what you want."
        ),
        "same_io": (
            "error: the output would overwrite the input file. Add "
            "--in-place if rewriting the file itself is what you want "
            "(a backup is made first)."
        ),
        "in_place_stdin": "error: --in-place does not work with standard input.",
        "output_stdin": (
            "error: --output does not work with standard input; the "
            "repaired text goes to standard output instead."
        ),
        "not_a_zip": (
            "error: {path} is not a zip archive (or it is damaged). "
            "Nothing was written."
        ),
        "zip_ok": "{name}: all {count} file name(s) in this archive are fine.",
        "zip_found": "{name}: {count} garbled file name(s) in this archive:",
        "zip_renamed": "  {shown}  ->  {repaired}",
        "zip_list_only": (
            "this was a listing only — the archive was not changed. "
            "Add --extract DIR to unpack it with repaired names, or "
            "--rewrite OUT.zip for a fixed copy."
        ),
        "zip_extracted": "extracted {count} file(s) to {dir}",
        "zip_skipped": (
            "warning: skipped {name} — it would have been written "
            "outside the destination folder."
        ),
        "zip_rewrote": "wrote {path} with {count} file name(s) repaired",
        "zip_rewrite_same": (
            "error: the rewritten archive would overwrite the "
            "original. Choose a different --rewrite path."
        ),
        "zip_unsupported": (
            "error: {path} contains entries this tool cannot read "
            "(encrypted, or compressed with a method it does not "
            "support). Nothing more was written."
        ),
    },
    "zh": {
        "no_such_file": "错误：文件不存在：{path}",
        "read_failed": "错误：读不了 {path}：{reason}",
        "write_failed": "错误：写不了 {path}：{reason}",
        "is_binary": (
            "错误：{path} 看起来是二进制文件，不是文本——里面有 NUL "
            "字节。encoding-doctor 只能修文本文件（字幕、.txt、.csv "
            "等）。没有写入任何文件。"
        ),
        "stdin_binary": "错误：输入看起来是二进制数据，不是文本。没有写入任何内容。",
        "unreadable": (
            "错误：{path} 没法按 UTF-8、GB18030 或 Big5 读成文本。"
            "它可能是二进制文件，或者用了这个工具不认识的编码。"
            "没有写入任何文件。"
        ),
        "unreadable_stdin": "错误：输入没法按 UTF-8、GB18030 或 Big5 读成文本。没有写入任何内容。",
        "state_clean": "{name}：没问题——没有发现乱码。",
        "state_mojibake": "{name}：发现乱码——{cause}。",
        "state_legacy": "{name}：不是乱码，但{cause}。大多数工具期望 UTF-8。",
        "state_damaged": (
            "{name}：文件有损坏——{lost} 个字在文件到你手里之前就已经"
            "丢了，找不回来。"
        ),
        "state_uncertain": (
            "{name}：这个文件看着可疑，但没找到有把握的修法。"
            "文件保持原样，没有动它。"
        ),
        "caused_by": "原因：{cause}",
        "lines_changed": "改动的行数：{total} 行里改了 {changed} 行",
        "before": "修之前：{sample}",
        "after": "修之后：{sample}",
        "damaged_note": "能读的部分仍然可以修；丢失的字在输出里保留为 �。",
        "content_starts": "内容开头：{sample}",
        "check_only": "这只是检查——没有写入任何文件。运行 fix 可以真正修复。",
        "already_fine": "{name}：不用修——文件本身没问题。",
        "uncertain_no_fix": "{name}：没找到有把握的修法，所以没有写入任何文件。文件保持原样。",
        "wrote": "已写入 {path}",
        "wrote_stdout": "修复后的文本已输出到标准输出",
        "backup": "原件已备份到 {path}",
        "output_exists": (
            "错误：{path} 已经存在，没有覆盖它。把它移走、用 --output "
            "换个名字，或者确实想替换它的话加上 --force。"
        ),
        "same_io": (
            "错误：输出会覆盖输入文件本身。确实想改原文件的话加上 "
            "--in-place（会先做一份备份）。"
        ),
        "in_place_stdin": "错误：--in-place 不能用在标准输入上。",
        "output_stdin": "错误：--output 不能用在标准输入上；修复后的文本会直接输出到标准输出。",
        "not_a_zip": "错误：{path} 不是 zip 压缩包（或者已经损坏）。没有写入任何文件。",
        "zip_ok": "{name}：这个压缩包里的 {count} 个文件名都没问题。",
        "zip_found": "{name}：这个压缩包里有 {count} 个乱码文件名：",
        "zip_renamed": "  {shown}  ->  {repaired}",
        "zip_list_only": (
            "这只是列出来看看——压缩包没有改动。加上 --extract 目录 "
            "可以按修好的名字解压，或者用 --rewrite 新包.zip 生成一个修好的压缩包。"
        ),
        "zip_extracted": "已解压 {count} 个文件到 {dir}",
        "zip_skipped": "警告：跳过了 {name}——它会写到目标文件夹外面。",
        "zip_rewrote": "已写入 {path}，修好了 {count} 个文件名",
        "zip_rewrite_same": "错误：新压缩包会覆盖原包。给 --rewrite 换一个路径。",
        "zip_unsupported": "错误：{path} 里有这个工具读不了的条目（加密的，或者用了它不支持的压缩方法）。没有再写入任何内容。",
    },
}


def _detect_lang(explicit: str | None) -> str:
    if explicit:
        return explicit
    for var in ("ENCODING_DOCTOR_LANG", "LC_ALL", "LANG"):
        value = os.environ.get(var, "")
        if value:
            return "zh" if value.lower().startswith("zh") else "en"
    return "en"


def _explain_chain(chain: str | None, lang: str) -> str:
    if not chain:
        return ""
    info = CHAIN_INFO[lang]
    if chain.startswith("per-line: "):
        rest = chain[len("per-line: "):]
        explained = ", ".join(
            _explain_chain(one, lang) for one in rest.split(", "))
        return info["per-line"] + explained
    parts = [info.get(step, step) for step in chain.split("+")]
    return info["then"].join(parts)


def _display(sample: str, limit: int = 60) -> str:
    """One-line, terminal-safe rendering of a text sample."""
    out = []
    for ch in sample:
        o = ord(ch)
        if o < 0x20 or 0x7F <= o <= 0x9F:
            out.append(f"\\x{o:02x}")
        else:
            out.append(ch)
    text = "".join(out)
    if len(text) > limit:
        text = text[:limit] + "…"
    return text


def _report(diag: Diagnosis, name: str, msg: dict, lang: str,
            stream=None) -> None:
    if diag.state == "clean":
        print(msg["state_clean"].format(name=name), file=stream)
        return
    if diag.state == "mojibake":
        print(msg["state_mojibake"].format(
            name=name, cause=_explain_chain(diag.chain, lang)), file=stream)
    elif diag.state == "legacy":
        print(msg["state_legacy"].format(
            name=name, cause=_explain_chain(diag.chain, lang)), file=stream)
    elif diag.state == "damaged":
        print(msg["state_damaged"].format(name=name, lost=diag.lost_chars), file=stream)
        if diag.chain:
            print(msg["caused_by"].format(
                cause=_explain_chain(diag.chain, lang)), file=stream)
        print(msg["damaged_note"], file=stream)
    else:  # uncertain
        print(msg["state_uncertain"].format(name=name), file=stream)
        return
    if diag.lines_total > 1:
        print(msg["lines_changed"].format(
            changed=diag.lines_changed, total=diag.lines_total), file=stream)
    if diag.state == "legacy" and diag.sample_after:
        print(msg["content_starts"].format(
            sample=_display(diag.sample_after)), file=stream)
    elif diag.sample_before or diag.sample_after:
        print(msg["before"].format(sample=_display(diag.sample_before)), file=stream)
        print(msg["after"].format(sample=_display(diag.sample_after)), file=stream)


def _read_input(path_arg: str, msg: dict) -> tuple[bytes, str] | None:
    """Return (data, display_name) or None after printing an error."""
    if path_arg == "-":
        return sys.stdin.buffer.read(), "-"
    path = Path(path_arg)
    if not path.is_file():
        print(msg["no_such_file"].format(path=path), file=sys.stderr)
        return None
    try:
        return path.read_bytes(), path_arg
    except OSError as exc:
        print(msg["read_failed"].format(path=path, reason=exc.strerror or exc),
              file=sys.stderr)
        return None


def _cmd_check(args: argparse.Namespace, msg: dict, lang: str) -> int:
    got = _read_input(args.file, msg)
    if got is None:
        return 2
    data, name = got
    try:
        diag = diagnose(data)
    except BinaryFileError:
        key = "stdin_binary" if name == "-" else "is_binary"
        print(msg[key].format(path=name), file=sys.stderr)
        return 2
    if diag.state == "damaged" and diag.encoding_in == "unknown":
        key = "unreadable_stdin" if name == "-" else "unreadable"
        print(msg[key].format(path=name), file=sys.stderr)
        return 2
    _report(diag, name, msg, lang)
    if diag.state != "clean":
        print(msg["check_only"])
        return 1
    return 0


def _default_output(input_path: Path) -> Path:
    if input_path.suffix:
        return input_path.with_name(
            f"{input_path.stem}.fixed{input_path.suffix}")
    return input_path.with_name(input_path.name + ".fixed")


def _next_backup(path: Path) -> Path:
    candidate = path.with_name(path.name + ".bak")
    counter = 1
    # A dangling symlink "does not exist" but writing to it would
    # follow it and create whatever it points at, somewhere else
    # entirely. It counts as taken, like any other backup name.
    while candidate.exists() or candidate.is_symlink():
        candidate = path.with_name(f"{path.name}.bak{counter}")
        counter += 1
    return candidate


def _same_file(a: Path, b: Path) -> bool:
    """Would writing to ``b`` overwrite ``a``? Covers hard links,
    which resolve() cannot see: two names, one file."""
    if a.resolve() == b.resolve():
        return True
    try:
        return a.exists() and b.exists() and os.path.samefile(a, b)
    except OSError:
        return False


def _cmd_fix(args: argparse.Namespace, msg: dict, lang: str) -> int:
    if args.file == "-":
        if args.in_place:
            print(msg["in_place_stdin"], file=sys.stderr)
            return 2
        if args.output:
            print(msg["output_stdin"], file=sys.stderr)
            return 2
    got = _read_input(args.file, msg)
    if got is None:
        return 2
    data, name = got
    try:
        repaired, diag = repair_bytes(data)
    except BinaryFileError:
        key = "stdin_binary" if name == "-" else "is_binary"
        print(msg[key].format(path=name), file=sys.stderr)
        return 2
    if diag.state == "damaged" and diag.encoding_in == "unknown":
        key = "unreadable_stdin" if name == "-" else "unreadable"
        print(msg[key].format(path=name), file=sys.stderr)
        return 2

    if name == "-":
        # Standard output is the repaired text and nothing else:
        # the report goes to standard error, and when there is
        # nothing to repair the input passes through unchanged, so
        # a pipeline never loses the file or gains a report in the
        # middle of it.
        if diag.state == "clean":
            sys.stdout.buffer.write(data)
            print(msg["already_fine"].format(name=name),
                  file=sys.stderr)
            return 0
        if diag.state == "uncertain" or not diag.changed:
            sys.stdout.buffer.write(data)
            print(msg["uncertain_no_fix"].format(name=name),
                  file=sys.stderr)
            return 1
        _report(diag, name, msg, lang, stream=sys.stderr)
        sys.stdout.buffer.write(repaired)
        print(msg["wrote_stdout"], file=sys.stderr)
        return 0

    if diag.state == "clean":
        print(msg["already_fine"].format(name=name))
        return 0
    if diag.state == "uncertain" or not diag.changed:
        print(msg["uncertain_no_fix"].format(name=name))
        return 1

    _report(diag, name, msg, lang)

    input_path = Path(name)
    if args.in_place:
        output_path = input_path
    elif args.output:
        output_path = Path(args.output)
    else:
        output_path = _default_output(input_path)
    if _same_file(input_path, output_path) and not args.in_place:
        print(msg["same_io"], file=sys.stderr)
        return 2
    if (output_path.exists() or output_path.is_symlink()) \
            and not args.in_place and not args.force:
        # A dangling symlink counts as existing: writing through
        # it would create its target, wherever that points.
        print(msg["output_exists"].format(path=output_path), file=sys.stderr)
        return 2
    try:
        # The backup and a freshly created output carry the same
        # content as the original, so they keep its permissions:
        # repairing a private file must not publish a readable
        # copy of it next to it.
        mode = stat.S_IMODE(input_path.stat().st_mode)
        if args.in_place:
            backup = _next_backup(input_path)
            backup.write_bytes(data)
            backup.chmod(mode)
            print(msg["backup"].format(path=backup))
        output_is_new = not output_path.exists()
        output_path.write_bytes(repaired)
        if output_is_new and not args.in_place:
            output_path.chmod(mode)
    except OSError as exc:
        print(msg["write_failed"].format(
            path=output_path, reason=exc.strerror or exc), file=sys.stderr)
        return 2
    print(msg["wrote"].format(path=output_path))
    return 0


def _cmd_zipfix(args: argparse.Namespace, msg: dict, lang: str) -> int:
    import zipfile as _zipfile

    from . import zipfix

    path = Path(args.archive)
    if not path.is_file():
        print(msg["no_such_file"].format(path=path), file=sys.stderr)
        return 2
    try:
        entries = zipfix.inspect_archive(path)
    except (_zipfile.BadZipFile, _zipfile.LargeZipFile, OSError) as exc:
        reason = exc.strerror if isinstance(exc, OSError) and exc.strerror else None
        if reason:
            print(msg["read_failed"].format(path=path, reason=reason),
                  file=sys.stderr)
        else:
            print(msg["not_a_zip"].format(path=path), file=sys.stderr)
        return 2
    broken = [e for e in entries if e.repaired_name is not None]

    acted = False
    if args.extract:
        dest = Path(args.extract)
        skipped: list[str] = []
        try:
            written = zipfix.extract_archive(path, dest, skipped)
        except (RuntimeError, NotImplementedError):
            # Encrypted entries and compression methods zipfile
            # does not implement raise these, not BadZipFile.
            print(msg["zip_unsupported"].format(path=path),
                  file=sys.stderr)
            return 2
        except _zipfile.BadZipFile:
            print(msg["not_a_zip"].format(path=path), file=sys.stderr)
            return 2
        except OSError as exc:
            print(msg["write_failed"].format(
                path=dest, reason=exc.strerror or exc), file=sys.stderr)
            return 2
        for name in skipped:
            print(msg["zip_skipped"].format(name=_display(name, 80)),
                  file=sys.stderr)
        print(msg["zip_extracted"].format(count=len(written), dir=dest))
        acted = True
    if args.rewrite:
        out_path = Path(args.rewrite)
        if _same_file(path, out_path):
            print(msg["zip_rewrite_same"], file=sys.stderr)
            return 2
        if (out_path.exists() or out_path.is_symlink()) and not args.force:
            print(msg["output_exists"].format(path=out_path),
                  file=sys.stderr)
            return 2
        try:
            changed = zipfix.rewrite_archive(path, out_path)
        except (RuntimeError, NotImplementedError):
            print(msg["zip_unsupported"].format(path=path),
                  file=sys.stderr)
            return 2
        except _zipfile.BadZipFile:
            print(msg["not_a_zip"].format(path=path), file=sys.stderr)
            return 2
        except OSError as exc:
            print(msg["write_failed"].format(
                path=out_path, reason=exc.strerror or exc), file=sys.stderr)
            return 2
        print(msg["zip_rewrote"].format(path=out_path, count=changed))
        acted = True
    if acted:
        return 0

    if not broken:
        print(msg["zip_ok"].format(name=args.archive, count=len(entries)))
        return 0
    print(msg["zip_found"].format(name=args.archive, count=len(broken)))
    for entry in broken:
        print(msg["zip_renamed"].format(
            shown=_display(entry.shown_name, 80),
            repaired=_display(entry.repaired_name or "", 80)))
    print(msg["zip_list_only"])
    return 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="encoding-doctor",
        description="Diagnose and repair garbled Chinese text "
                    "(mojibake) in text files and zip archives.",
    )
    parser.add_argument("--version", action="version",
                        version=f"encoding-doctor {__version__}")
    parser.add_argument("--lang", choices=("en", "zh"), default=None,
                        help="message language: en or zh (default: "
                             "from locale / ENCODING_DOCTOR_LANG)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_check = sub.add_parser(
        "check", help="look at a file and report what is wrong "
                      "(writes nothing)")
    p_check.add_argument("file", help="file to check, or - for stdin")
    p_check.add_argument("--lang", choices=("en", "zh"),
                         default=argparse.SUPPRESS,
                         help="message language: en or zh")

    p_fix = sub.add_parser(
        "fix", help="repair a file, writing <name>.fixed.<ext> "
                    "unless told otherwise")
    p_fix.add_argument("file", help="file to repair, or - for stdin")
    p_fix.add_argument("--in-place", action="store_true",
                       help="rewrite the file itself, after making a "
                            ".bak backup")
    p_fix.add_argument("-o", "--output", default=None,
                       help="write the repaired text to this path")
    p_fix.add_argument("--force", action="store_true",
                       help="overwrite the output file if it exists")
    p_fix.add_argument("--lang", choices=("en", "zh"),
                       default=argparse.SUPPRESS,
                       help="message language: en or zh")

    p_zip = sub.add_parser(
        "zipfix", help="repair garbled file names inside a zip "
                       "archive (GBK names stored without the "
                       "UTF-8 flag)")
    p_zip.add_argument("archive", help="the .zip file")
    p_zip.add_argument("--extract", metavar="DIR", default=None,
                       help="extract to DIR using the repaired names")
    p_zip.add_argument("--rewrite", metavar="OUT", default=None,
                       help="write a fixed copy of the archive to OUT")
    p_zip.add_argument("--force", action="store_true",
                       help="overwrite the --rewrite target if it exists")
    p_zip.add_argument("--lang", choices=("en", "zh"),
                       default=argparse.SUPPRESS,
                       help="message language: en or zh")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    lang = _detect_lang(args.lang)
    msg = MESSAGES[lang]
    try:
        if args.command == "check":
            return _cmd_check(args, msg, lang)
        if args.command == "fix":
            return _cmd_fix(args, msg, lang)
        if args.command == "zipfix":
            return _cmd_zipfix(args, msg, lang)
    except BrokenPipeError:
        # The reader at the other end of the pipe went away
        # (`fix - | head`). That is not an error worth a
        # traceback; point stdout at /dev/null so the interpreter
        # shutdown flush stays quiet too, and exit nonzero.
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except OSError:
            pass
        return 1
    parser.error(f"unknown command: {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
