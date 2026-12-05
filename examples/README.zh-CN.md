# 示例

[English](README.md) | **简体中文**

下面每一段输出都是对本文件夹里样本文件的真实运行结果——这些
样本是故意按真实文件会坏掉的方式弄坏的。没有任何编造。

## 1. 最经典的一种：GBK 字节被当成 Latin-1 打开

`garbled-note.txt` 本来是一段正常的中文笔记，直到某个程序把
它的 GBK 字节当成 Latin-1 打开、又把结果存了下来：

```
ÏÂÔØºÃµÄÐ¡Ëµ´ò¿ªÈ«ÊÇÂÒÂë£¬¿´×Å¾ÍÍ·ÌÛ¡£ÐÒºÃÕâÖÖÎÊÌâ´ó¶àÄÜÐÞ»ØÀ´£¬ÄÄÅÂÊÇµÚ¶þ´ÎÁË¡£
```

运行检查：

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

`.fixed.txt` 里就是原来的笔记，一字不差。这种坏法不丢信息，
所以能完整修回来。

## 2. 最难缠的一种：UTF-8 被当成 GBK 打开，还丢了字

`garbled-subtitle.srt` 经历的是最常见的坏法——UTF-8 字节被
当成 GBK 读——而且读它的程序把用不上的字节替换成了 `�`。
那些字是真的没了，任何工具都不可能诚实地把它们变回来。
工具能做的是把活下来的每个字都准确无误地恢复出来：

```bash
$ encoding-doctor check garbled-subtitle.srt --lang zh
garbled-subtitle.srt：发现乱码——逐行修复：UTF-8 文本被当成 GBK 打开并重新保存。
改动的行数：11 行里改了 3 行
修之前：娴嬭�曞�楀�曪�氫�婂ぉ��勫ぉ姘斿�堝ソ锛屾�戜滑�嚭�幓璧拌蛋���
修之后：测�����天�天气�好，�们��走走�
这只是检查——没有写入任何文件。运行 fix 可以真正修复。
```

修好的那一行里，每个字都是原文真正有过的字；`�` 的位置就是
原文已经丢失的地方。

## 3. 根本不是乱码：一个 GB18030 文件

`legacy-novel.txt` 从来没被弄坏过——它只是用 GB18030 而不是
UTF-8 写的，而很多现代工具打不开这种文件：

```bash
$ encoding-doctor check legacy-novel.txt --lang zh
legacy-novel.txt：不是乱码，但文件本身是 GB18030 编码，不是 UTF-8。大多数工具期望 UTF-8。
内容开头：第一章
这只是检查——没有写入任何文件。运行 fix 可以真正修复。
```

`fix` 会把它转成 UTF-8，文字本身一个字都不变。

## 4. 压缩包里的乱码文件名

`gbk-names.zip` 是在中文 Windows 上打的包，所以里面的文件名
是没带 UTF-8 标记的 GBK 字节：

```bash
$ encoding-doctor zipfix gbk-names.zip
gbk-names.zip: 2 garbled file name(s) in this archive:
  ╨í╦╡╡┌╥╗╒┬.txt  ->  小说第一章.txt
  ═╝╞¼/╖τ╛░.jpg  ->  图片/风景.jpg
this was a listing only — the archive was not changed. Add --extract DIR to unpack it with repaired names, or --rewrite OUT.zip for a fixed copy.
```

`--extract unpacked/` 会按修好的名字解压（路径经过清理，
恶意的 `../../evil.txt` 条目只会落到目标文件夹里变成
`evil.txt`，跑不出去）；`--rewrite fixed.zip` 会生成一个
文件名正确的副本，里面的文件内容一字节都不变。
