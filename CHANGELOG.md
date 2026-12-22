# Changelog

**English** | [简体中文](CHANGELOG.zh-CN.md)

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/).

## [0.1.2] - 2026-12-21

### Fixed

- Packaging metadata moved to the current SPDX license form
  before setuptools drops the old table form in February 2027.
- `fix -` mixed its report into standard output, so the documented
  pipeline wrote the report into the repaired file; with clean
  input the original text was lost entirely. The report now goes
  to standard error, and clean or undecidable input passes through
  unchanged.
- A very long garbled line (a novel paragraph on one line, say)
  crashed with a RecursionError traceback. The byte reconstruction
  is now iterative.
- A UTF-8 file with one or two ruined bytes was reported as
  unreadable instead of damaged, with the lost-character count
  wrong. It is now salvaged and the holes are counted honestly,
  for English text too.
- A dangling symlink at the backup or output path was followed,
  creating whatever it pointed at. It now counts as taken: the
  backup moves to the next numbered name, an explicit output is
  refused. The same applies to `zipfix --rewrite`.
- Writing the repaired copy over a hard link to the input
  overwrote the original with no backup. Same-file checks now see
  hard links, not just resolved paths.
- Repairing a private (0600) file produced a group-readable backup
  and copy. Both now keep the original's permissions.
- Archives with encrypted entries or compression methods the tool
  cannot read (PPMd, for example) crashed `zipfix --extract` and
  `--rewrite` with a traceback. They now get a plain bilingual
  error. Extraction and rewriting also stream entries instead of
  holding each one in memory.
- Closing the pipe early (`fix - | head`) ended in a traceback and
  exit code 120. It now exits quietly with code 1.
- cp437 zip names like `señor.txt` were "repaired" into Chinese:
  the ñ byte pairs with the next letter into a common character.
  A single ideograph inside a mostly Latin name no longer counts
  as mojibake evidence; real one-character Chinese names still
  repair.

## [0.1.1] - 2026-12-05

### Fixed

- Zip extraction could be escaped through a symlink: entry names
  were sanitized, but if the destination folder already contained
  a symlink (`link` pointing somewhere else), an entry named
  `link/pwned.txt` was written through it, outside the
  destination. Every target is now resolved and checked against
  the resolved destination before anything is created or
  written; an entry that would land outside is skipped and
  reported instead.
- Drive-relative path components survived sanitization: only a
  bare `C:` was dropped, so `D:escape.txt` passed through
  unchanged. A drive prefix is now stripped from any component
  that carries one (`D:escape.txt` becomes `escape.txt`, and
  `Z:..` is dropped like a plain `..`).
- `zipfix --extract` crashed with a traceback when the
  destination was an existing file; the `--rewrite` path could
  leak the same kind of error. Both now report a plain error
  and exit nonzero, like every other expected failure.
- `repair_bytes` dropped a UTF-8 byte order mark (BOM) whenever
  the diagnosis was clean and nothing was repaired (BOM +
  `hello` came back as just `hello`). The BOM policy is now
  byte-faithful in, byte-faithful out: a BOM in the input is
  always preserved in the output, repaired or not.
- Windows-made archives whose directory entries end in a
  backslash (`folder\`) crashed extraction — the entry was
  treated as a file, and writing `folder\child.txt` then
  failed. Separators are normalized before the directory check,
  so such archives extract into a proper folder tree.

## [0.1.0] - 2026-12-05

### Fixed

- Symbol-only strings (e.g. `☆※～△`, `℃～→％`) were "repaired"
  into Chinese characters: the chains re-encode symbols as GBK
  byte pairs, and very short strings carry too little context for
  the score margin to reject the result. An evidence guard now
  runs first — text with no letter-like characters at all (no
  ideographs, kana, hangul or other letters, no Latin-1 garbling
  letters) is never a repair candidate, whole-file or per-line,
  and stays byte-identical.

### Added

- `check` command: report-only diagnosis (clean / mojibake /
  legacy encoding / damaged / uncertain) with the accident
  explained in plain words and a before→after sample. Exit codes
  distinguish fine (0), fixable (1) and unreadable (2).
- `fix` command: writes `<name>.fixed.<ext>` by default;
  `--in-place` rewrites the file after making a numbered `.bak`
  backup; `-o` picks the output; stdin/stdout supported; an
  existing output is never overwritten without `--force`.
- Repair engine: candidate chains reversing the usual accidents —
  UTF-8 read as GBK/GB18030/Big5, GBK/Big5 read as
  Latin-1/Windows-1252, GBK↔Big5 mix-ups, and double encoding —
  each scored against the original by character plausibility
  (GB2312 levels and the Big5 common block as the common/rare
  split). A repair is applied only when it beats the original by
  a clear margin.
- A Windows-faithful GBK reversal: byte 0x80 as the euro sign,
  duplicate GB18030 codes resolved per character, so the
  娴嬭瘯-style garbage real programs produce can be reversed,
  not just the textbook kind.
- Loss-aware repair: when characters were already replaced with
  `�` by an earlier program, the line is reconstructed on the
  byte stream — surviving characters come back exactly, lost
  ones stay marked, nothing is invented.
- Per-line repair for mixed files, UTF-16 and legacy
  GB18030/Big5 transcoding to UTF-8.
- A foreign-script guard: coherent Russian, Greek, Japanese,
  Korean and other documents are never "repaired" into Chinese.
- `zipfix` command: lists entry names stored as GBK bytes
  without the UTF-8 flag and shows the repaired names;
  `--extract DIR` unpacks with repaired names and path-traversal
  sanitization; `--rewrite OUT` writes a UTF-8-flagged copy with
  byte-identical contents.
- Bilingual plain-language messages (English / 简体中文, `--lang`)
  and plain refusals — never a traceback — for binary files,
  undecodable input and missing files.
- Test suite (300+ cases): garble-and-restore over Chinese
  corpora (prose, subtitles, CSV, traditional characters, short
  phrases), a must-not-touch clean corpus (Japanese, Korean,
  Russian, French, German, Vietnamese, code, emoji), lossy
  real-world garbles with an exact-survivors property, CLI
  behaviour, and hand-packed GBK-named zip archives including
  traversal attacks.
