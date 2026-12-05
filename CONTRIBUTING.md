# Contributing

**English** | [简体中文](CONTRIBUTING.zh-CN.md)

Thanks for taking a look. This tool handles files people care
about — novels they collected, subtitles they timed — so the bar
is: never make a file worse, and never claim a repair you didn't
make.

## Development setup

```bash
python3 -m venv .venv
.venv/bin/pip install -e . pytest
```

Run the tests:

```bash
.venv/bin/python -m pytest -q
```

## Ground rules

- **Standard library only.** Zero runtime dependencies is a
  feature of this tool, not a limitation to work around.
- **A false fix is the worst bug.** Any change to scoring or to
  the repair chains has to keep the clean corpus untouched: the
  must-not-touch tests (clean Chinese, Japanese, Korean, Russian,
  code, emoji, …) are the release gate, not a formality. If a
  change trades a new repair for a new false fix, the trade is
  wrong.
- **Lost characters are reported, never invented.** If a change
  makes damaged files look prettier by guessing, it will be
  rejected. The honest `�` is the feature.
- **New accident shapes need corpus cases.** If you teach the
  engine a new mis-encoding chain, add garble-and-restore cases
  to `tests/corpus.py` plus a clean-corpus case that resembles
  the new chain's output, so the next person can see both sides.
- **Messages stay bilingual and plain.** User-facing strings live
  in the catalogs in `cli.py`; add both languages, in words a
  non-programmer can follow, saying what happened and what to do
  next. No tracebacks for expected failures.
- **Tests for behaviour, not for implementation.** The zip tests
  pack archives by hand on purpose: Python's zipfile cannot write
  the legacy format this tool exists to repair.

## Reporting bugs

The most useful bug report is a small file (or a few lines) that
the tool gets wrong: a garbled file it cannot fix, or worse, a
healthy file it wants to change. Say what program produced the
file if you know — new accident shapes are how this tool learns.
