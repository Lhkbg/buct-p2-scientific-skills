# BUCT P2：十个科研任务 Skill 包

本目录包含十个可独立打包的竞赛 Skill，以及需求、复核和发布工具。实现目标是完成通用工作流并提供可复核的本地证据，不包含正式案例答案。

公开仓库：[Lhkbg/buct-p2-scientific-skills](https://github.com/Lhkbg/buct-p2-scientific-skills)。每个提交包根目录的 `GITHUB_URL.txt` 指向本仓库内对应题目目录，第二行指定入口 `SKILL.md`。十题已提交并进入官方评分队列，attempt ID、bundle 哈希和状态见 `SUBMISSION_RECORD.md`。

## 目录

- `submissions/01-data-cleaning/`：保守科研数据清洗。
- `submissions/02-statistical-analysis/`：统计推断、效应量、区间与多重校正。
- `submissions/03-data-visualization/`：真实科研图与绘图数据交付。
- `submissions/04-multistep-analysis/`：带哈希检查点和恢复机制的五阶段分析。
- `submissions/05-series-figure-style/`：系列图素材映射、风格统一与 SVG/PNG 审计。
- `submissions/06-bilingual-figure-labels/`：中英科研标签精确修正与保护区检查。
- `submissions/07-artwork-export-preflight/`：TIFF/PDF/EPS 导出和实测预检。
- `submissions/08-paper-to-presentation/`：证据先行的论文转 PPT。
- `submissions/09-presentation-generation-editing/`：PPT 整稿生成、局部编辑、diff 与回退。
- `submissions/10-template-layout-adaptation/`：真实母版/layout 的整册模板适配。

各包的 `SKILL.md` 是正式执行说明，`references/acceptance.md` 定义实际产物、学术核验、三态和异常矩阵，`evals/trigger_cases.json` 提供人工设计的正负路由回归样例，`SUBMISSION.md` 说明设计、实测和限制，`requirements.txt` 声明 Python 依赖。测试夹具全部标注为 synthetic；路由样例不是模型准确率实验。

## 安装与复核

在本目录运行：

```bash
python -m pip install -r requirements.txt
python verify_packages.py
```

完整 PPT 测试还需要 LibreOffice/`soffice`；EPS 预检需要 Ghostscript。脚本会检查每个包的文件数、大小、UTF-8 文本、符号链接、YAML 入口、Python AST 和禁用文件，并运行核心正向及负向测试。结果写入 `verification.json`。

构建独立上传包和总包：

```bash
python verify_packages.py --build
```

发布文件在 `release/`：每题一个 ZIP，ZIP 根目录直接包含该题的 `SKILL.md`；另有汇总 ZIP 和 `SHA256SUMS.txt`。提交前仍应在目标 Harness 中用获授权的正式案例运行，并逐页/逐图查看实际产物。

## 重要边界

- 已通过官方 CLI 获取十题正式任务书，但未在本地取得或运行三个固定官方案例，故没有官方运行结果、分数或相对基础 Agent 的增益数据。
- G01/G04 的静态 SVG 测试只验证规则，不代替正式环境要求的生图/图像编辑模型调用。
- 自动几何、像素、XML、PDF 和字体检查不能代替科学内容与整册视觉检查。
- 原生 chart、SmartArt、OLE、动画等复杂跨 deck 对象并未承诺完整迁移。
- 十个包的公开 GitHub 目录均已通过未认证 API 请求复核，远程 `SKILL.md` 与本地哈希一致。

任务细则见 `REQUIREMENTS.md`，语义复核与实测范围见 `REVIEW.md`，参考仓库对照评分与优化结构见 `DESIGN_REVIEW.md`，机器结果见 `verification.json`。
