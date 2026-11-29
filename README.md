# K12 Worksheet Generator

把结构化的初中数学讲义导出为可打印的 A4 PDF 和可编辑的 Word。每次生成学生版和教师版，Word 里的常见分式、根式和上下标使用原生公式。

## 试运行

需要 Python 3.11+ 和支持中文及数学符号的 TrueType 字体。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install .
k12-worksheet sample --output-dir output
```

Windows PowerShell 可用 `.venv\Scripts\Activate.ps1` 激活环境。示例是一课反比例函数入门练习，运行时无需网络或 API Key。文件写入 `output/docx/`、`output/pdf/` 和 `output/figures/`。

PDF 会尝试系统已有的 Arial Unicode、文泉驿正黑或微软雅黑。如果自动查找失败，可将 `WORKSHEET_PDF_FONT` 指向已安装且允许嵌入的中文 TrueType `.ttf` 或 `.ttc` 文件。在 Debian/Ubuntu 上可以使用 `fonts-wqy-zenhei`。项目不分发字体。

## 导出自己的讲义

复制并修改[示例 JSON](src/k12_exercises_generator/examples/reciprocal-layout-sample.json)，然后运行：

```sh
k12-worksheet render lesson.json --minutes 90 --difficulty basic --output-dir output
```

输入包括学习目标、步骤、题目、答案、解析和时间安排。行内公式写成 `\(...\)`，算式校验用题目中的 `checks` 条目表示。检查覆盖输入结构、时间预算、部分算式和参数化题目的答案。未提供可计算证据的答案、证明和教学内容仍需人工审核。

两个 CLI 命令都在本地读取输入和导出文档。Python 调用者可显式使用 `generate_lesson()` 并传入生成适配器，或配置内置 MiniMax 适配器。远程适配会发送讲义请求与生成上下文，并在工作目录的 `data/runs/` 保存生成记录。请使用单独的工作目录，同时按实际使用场景控制输入内容。

```sh
python -m unittest discover -s tests -v
```

源码采用 [MIT](LICENSE)。依赖和第三方字体遵循各自许可。
