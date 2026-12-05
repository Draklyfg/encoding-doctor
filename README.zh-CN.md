# encoding-doctor

[![CI](https://github.com/Draklyfg/encoding-doctor/actions/workflows/ci.yml/badge.svg)](https://github.com/Draklyfg/encoding-doctor/actions/workflows/ci.yml)

[English](README.md) | **简体中文**

诊断和修复中文乱码。

你下载了一个字幕、一本 `.txt` 小说、一份 Excel 导出的 CSV，
或者一个从中文 Windows 机器上传来的压缩包，打开一看是这样：

```
娴嬭瘯鏂囨湰锛岃繖鏄竴娈垫祴璇曘€�
ÏÂÔØºÃµÄÐ¡Ëµ´ò¿ªÈ«ÊÇÂÒÂë
╨í╦╡╡┌╥╗╒┬.txt
```

这是三种不同的坏法，需要三种不同的修法，而一直以来没有一个
顺手的小工具专门干这个。`encoding-doctor` 就是来干这个的：

```bash
$ encoding-doctor check movie.srt
movie.srt：发现乱码——逐行修复：UTF-8 文本被当成 GBK 打开并重新保存。
改动的行数：11 行里改了 3 行
修之前：娴嬭�曞�楀�曪�氫�婂ぉ��勫ぉ姘斿�堝ソ锛屾�戜滑�嚭�幓璧拌蛋���
修之后：测�����天�天气�好，�们��走走�
这只是检查——没有写入任何文件。运行 fix 可以真正修复。

$ encoding-doctor fix movie.srt
...
wrote movie.fixed.srt
```

## 安装

需要 Python 3.11+。没有运行时依赖——只用标准库。

```bash
pip install .
```

装好后会有 `encoding-doctor` 命令可用。也可以在源码目录里用
`python -m encoding_doctor` 运行。

## 用法

### 先看一眼：`check`

```bash
encoding-doctor check <文件>
```

报告文件出了什么问题——没问题、乱码（以及是怎么乱的）、是
老编码写的文件、部分损坏、或者可疑但没把握修——并给出一处
修前→修后的对照。不写任何文件。退出码 0 表示文件没问题，
1 表示有可用的修法，2 表示这文件根本读不成文本。

### 修复：`fix`

```bash
encoding-doctor fix <文件>             # 写出 <名>.fixed.<扩展名>
encoding-doctor fix <文件> --in-place  # 改原文件，但先做 .bak 备份
encoding-doctor fix <文件> -o out.txt  # 指定输出路径
cat garbled.srt | encoding-doctor fix - > repaired.srt
```

不加 `--in-place` 就绝不动原文件；加了也会先做备份（`.bak`，
已存在就 `.bak1`、`.bak2`……备份永远不会被悄悄覆盖）。如果
文件其实是好的，或者找不到有把握的修法，`fix` 什么都不写，
并把原因讲清楚。

### 压缩包：`zipfix`

在中文 Windows 上打的 zip 包，文件名是没带 UTF-8 标记的 GBK
字节，到了别的系统上全是乱码名字。`zipfix` 可以列出、按修好
的名字解压、或者生成一个修好的副本：

```bash
encoding-doctor zipfix downloads.zip                  # 列出乱码文件名
encoding-doctor zipfix downloads.zip --extract out/   # 按修好的名字解压
encoding-doctor zipfix downloads.zip --rewrite fixed.zip
```

解压时会清理路径：名为 `../../evil.txt` 的条目只会落到目标
文件夹里变成 `evil.txt`，跑不出去。`--rewrite` 生成的副本里
文件名是带 UTF-8 标记的正确名字，文件内容一字节不变。

### 语言

消息默认是英文；加 `--lang zh`、使用中文语言环境、或者设置
`ENCODING_DOCTOR_LANG=zh` 都会切换成中文。

## 能修哪些情况

- **UTF-8 被当成 GBK / GB18030 / Big5 读**——娴嬭瘯那种。
  包括 Windows/浏览器式的那种：途中用不上的字节被替换掉了，
  见下面「诚实的损坏」。
- **GBK 或 Big5 被当成 Latin-1 / Windows-1252 读**——ÏÂÔØ
  那种，常见于老 Excel 导出和字幕站。
- **双重编码**——同样的坏事发生了两次。
- **根本没乱、只是用 GB18030、Big5 或 UTF-16 写的文件**：
  转成 UTF-8。
- **混合文件**——一半行是好的、一半行是乱的——逐行修复。
- **zip 压缩包里的 GBK 文件名。**

## 安全承诺

一个会把好文件「修」坏的工具，比没有还糟。由此有三条规矩：

1. **候选修法必须明显比原文更合理才会被采用。** 候选是通过
   反推各种可能的坏法生成的，再按字符合理程度打分（常用汉字
   和正常标点分高；生僻字、控制字符、私用区字符和乱码标志
   字符分低）。没有候选明显胜出，原文就一个字不动。干净的
   中文、英文、日文、韩文、俄文、代码和 emoji 都在测试语料
   里，属于「绝不能碰」的那一类。完全不含类文字字符的文本
   ——只有符号、数字和标点——连候选都不会成为：没有任何
   一种坏法会产生这种文本，所以它永远原样不变。
2. **成篇的外语文档永远不会被「修」成中文。** 一整页俄文
   经过 GB18030 式的事故确实能变成看起来像中文的字；所以
   工具会先做文字系统检查，杜绝对健康文件干这种事。
3. **丢了的字就是丢了——而且明着丢。** 如果之前的某个程序
   已经把字节替换成了 `�`，那些字就找不回来了。工具会把
   活下来的每个字都准确恢复（重建是在字节流上做的，不会
   编字），在原文丢失的位置留下 `�`，并在报告里数清楚丢了
   几个。它绝不会猜一个字然后冒充是恢复出来的。

## 诚实的局限

- 只有当修复结果看起来是中文时才会动手。比如乱码的法文或
  韩文，最多被报告为可疑——改写别人的文件，证据门槛就该
  高一点。
- 很短的文本（两三个字）统计证据太少，工具宁可不动它。
- 损坏严重的文件可能只能恢复一部分。报告会说清已经丢了
  多少字，不会藏着。

## 示例

见 [`examples/`](examples/README.zh-CN.md)：对按真实坏法弄坏的
样本的真实运行记录，包括丢字的那种情况、以及诚实的部分修复
长什么样。

## 许可证

MIT
