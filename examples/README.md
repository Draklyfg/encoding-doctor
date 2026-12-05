# Examples

**English** | [简体中文](README.zh-CN.md)

Every output below is a real run against the sample files in this
folder — garbled on purpose, in the ways real files get garbled.
Nothing is mocked up.

## 1. The classic: GBK bytes opened as Latin-1

`garbled-note.txt` was a normal Chinese note until something opened
its GBK bytes as Latin-1 and saved the result:

```
ÏÂÔØºÃµÄÐ¡Ëµ´ò¿ªÈ«ÊÇÂÒÂë£¬¿´×Å¾ÍÍ·ÌÛ¡£...
```

```bash
$ encoding-doctor check garbled-note.txt
garbled-note.txt: garbled text found — GBK text was opened and re-saved as Latin-1.
before: ÏÂÔØºÃµÄÐ¡Ëµ´ò¿ªÈ«ÊÇÂÒÂë£¬¿´×Å¾ÍÍ·ÌÛ¡£ÐÒºÃÕâÖÖÎÊÌâ´ó¶àÄÜÐÞ»Ø
 after: 下载好的小说打开全是乱码，看着就头疼。幸好这种问题大多能修回来，哪怕是第二次了。
this was a check only — nothing was written. Run 'fix' to repair it.
```

```bash
$ encoding-doctor fix garbled-note.txt
...
wrote garbled-note.fixed.txt
```

The `.fixed.txt` is the original note, character for character.
Nothing about this accident destroys information, so the repair is
complete.

## 2. The nasty one: UTF-8 opened as GBK, with losses

`garbled-subtitle.srt` went through the most common accident of
all — UTF-8 bytes read as GBK — in a program that replaced the
bytes it could not use with `�`. Those characters are gone for
good, and no tool can honestly bring them back. What a tool *can*
do is recover every character that survived, exactly:

```bash
$ encoding-doctor check garbled-subtitle.srt
garbled-subtitle.srt: garbled text found — repaired line by line: UTF-8 text was opened and re-saved as GBK.
lines changed: 3 of 11
before: 娴嬭�曞�楀�曪�氫�婂ぉ��勫ぉ姘斿�堝ソ锛屾�戜滑�嚭�幓璧拌蛋���
 after: 测�����天�天气�好，�们��走走�
this was a check only — nothing was written. Run 'fix' to repair it.
```

Every character in the repaired line is a character the original
really had — the `�` marks are where the original is simply lost.
The same command in Chinese (`--lang zh`):

```bash
$ encoding-doctor check garbled-subtitle.srt --lang zh
garbled-subtitle.srt：发现乱码——逐行修复：UTF-8 文本被当成 GBK 打开并重新保存。
改动的行数：11 行里改了 3 行
修之前：娴嬭�曞�楀�曪�氫�婂ぉ��勫ぉ姘斿�堝ソ锛屾�戜滑�嚭�幓璧拌蛋���
修之后：测�����天�天气�好，�们��走走�
这只是检查——没有写入任何文件。运行 fix 可以真正修复。
```

## 3. Not garbled at all: a GB18030 file

`legacy-novel.txt` was never mangled — it is simply written in
GB18030 instead of UTF-8, which many modern tools refuse to open:

```bash
$ encoding-doctor check legacy-novel.txt --lang zh
legacy-novel.txt：不是乱码，但文件本身是 GB18030 编码，不是 UTF-8。大多数工具期望 UTF-8。
内容开头：第一章
这只是检查——没有写入任何文件。运行 fix 可以真正修复。
```

`fix` transcodes it to UTF-8; the text itself does not change.

## 4. Garbled names inside a zip

`gbk-names.zip` was packed on a Chinese Windows machine, so its
entry names are GBK bytes without the UTF-8 flag:

```bash
$ encoding-doctor zipfix gbk-names.zip
gbk-names.zip: 2 garbled file name(s) in this archive:
  ╨í╦╡╡┌╥╗╒┬.txt  ->  小说第一章.txt
  ═╝╞¼/╖τ╛░.jpg  ->  图片/风景.jpg
this was a listing only — the archive was not changed. Add --extract DIR to unpack it with repaired names, or --rewrite OUT.zip for a fixed copy.
```

`--extract unpacked/` unpacks with the repaired names (paths are
sanitized, so a hostile `../../evil.txt` entry lands inside the
target folder as `evil.txt`), and `--rewrite fixed.zip` produces
a copy of the archive with proper UTF-8 names and byte-identical
contents.
