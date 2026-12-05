# Changelog

**English** | [简体中文](CHANGELOG.zh-CN.md)

All notable changes to this project are documented here.
The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project uses [Semantic Versioning](https://semver.org/).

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
