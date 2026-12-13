# 发布与提交记录

记录时间：2026-12-13（UTC）。

## 公开仓库

- 仓库：[Lhkbg/buct-p2-scientific-skills](https://github.com/Lhkbg/buct-p2-scientific-skills)
- 首次公开提交：`ddc6b4769198ff5c76fa72a950e03be316217616`
- 十个题目目录均通过未携带凭据的 GitHub Contents API 请求，返回 HTTP 200；远程 `SKILL.md` 的 Git blob 哈希与本地文件一致。
- 每个提交包根目录均有 `GITHUB_URL.txt`，第一行指向对应题目目录，第二行为 `SKILL.md`。

## 合规与验证范围

正式任务书通过 Playground CLI 0.1.61 获取。十个包均通过文本文件、文件数量与大小、YAML 入口、必需 `SUBMISSION.md`/`GITHUB_URL.txt`、符号链接、Python AST 和禁用文件检查；24/24 核心测试通过。测试使用合成输入，运行期图像和 Office 文件未写入文本 Skill 包。通用凭据与本地工作区路径扫描无发现。

十个正式 ARM bundle 均先通过 `playground submit --dry-run`；会话记录通过 `playground trace validate`，10/10 JSONL 事件可用。轨迹明确标注为 SciMaster conversation-record 导出，不冒充 Codex/Claude/OpenCode 原生记录。

## 正式提交

下表 SHA-256 对应 dry-run 后实际上传的 bundle。所有 attempt 在上传后均返回 `submitted`，评分状态为 `queued`；下表不表示已经通过官方评测。

| 包 | Challenge ID | Attempt ID | Bundle SHA-256 | 当前评分状态 |
|---|---|---:|---|---|
| 01-data-cleaning | `challenge-a0e888fa` | `160143` | `3026012596c7ea8e6b96e5e672264c82a2033d2fad678f3f38ca25e8570949e1` | queued |
| 02-statistical-analysis | `challenge-c0e1e220` | `160145` | `880e75f5d381d1341eb273a56eb091d64930aa1fe09925053f8aa423eae33be4` | queued |
| 03-data-visualization | `challenge-9562cc8d` | `160146` | `0c385a107ae2e97dece55111a20bf6d5847a153d53f2267e9d486ea88c490ed0` | queued |
| 04-multistep-analysis | `agent-6aefb2fd` | `160147` | `5c1a99376f1e0f7863a0f995ed2b9a7651c236123834f924d1d72381ec5be72c` | queued |
| 05-series-figure-style | `challenge-c6011c12` | `160148` | `4ce98cc207b511324247159169adaed39755a24d811e2c2da37edc7a84d4070a` | queued |
| 06-bilingual-figure-labels | `challenge-f2630d48` | `160149` | `fa04fcd7d4a43ef5c4df476d3b7a4374e44b921b143f006806a5f73589e3ea17` | queued |
| 07-artwork-export-preflight | `challenge-aa714625` | `160150` | `a1b20a25635c4c1021411aa704ebff5484a24f1c6033dda93060ca2d4137ba3e` | queued |
| 08-paper-to-presentation | `ppt-c7b80f0d` | `160151` | `00dccf289626a1c9c64ba4e4ddb8cf96730f0393f451a1a40c3bfcc8fda709dc` | queued |
| 09-presentation-generation-editing | `ppt-6ad93034` | `160152` | `c4b8390b4e31b97f1c308149c0889e734d5bbba702d63a6fed18b87ee503122c` | queued |
| 10-template-layout-adaptation | `ppt-710fbc72` | `160153` | `f256f61440ce1d1cf609cd4cbb4e4227bbdb054b1d258a38347b2175262ec101` | queued |

查询命令：`playground status --attempt-id <Attempt ID>`。上传时的队列位置为 240–250，`displayScore=null`、`scoreIsFinal=false`，因此本记录不填写分数或排名。

首题 attempt 的页面 `harness` 字段由 CLI 自动记为 `opencode`；其 bundle provenance 和会话导出标明 SciMaster。其余九题在创建 attempt 时显式记录为 `SciMaster`。该差异不影响 bundle 的 SHA-256 或提交内容。

## 尚未获得的证据

本地未运行组织方三个固定案例，也未执行基础 Agent 对照。官方质量分、相对增益、图形模型编辑质量和最终排名必须等待平台评测；不得以本地 synthetic 测试代替这些结论。
