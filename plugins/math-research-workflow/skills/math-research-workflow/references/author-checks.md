# 本地证明，随稿说明

写好 `proof.md`，把实际核对过的内容写进同目录的 `verification.md`。没有 Lean 也可交付。例如：

~~~text
核验状态：作者自查，未独立复审
核验范围：核对了定理的两种情形。端点由证明末段的极限论证处理。
Lean 编译：无源码
~~~

若有 Lean，在自己的可信工程中用编辑器、`lean` 或 `lake env lean Proof.lean` 编译。按实际情况写“未编译”“已编译”“编译通过”“部分通过”或“编译失败”。注明具体文件与声明、所用环境、外引依据和未覆盖的步骤。例如：

~~~text
核验状态：作者自查
核验范围：只核对了有理数比较；由此推出谱隙结论的解析步骤见正文。
Lean 编译：编译通过

在 Lean 4.35.0 下检查了 verification/Bound.lean 中的 Bound.compare。
~~~

可用 `mathdesk result P --template ID --markdown` 登记。已有说明时直接沿用；仅把实际使用的 `.lean` 源码列入成果。工程、依赖缓存、编译产物和诊断日志留在作者本机。工作台和 PR 检查器核对材料与版本，不执行来稿，不把编译通过标成独立复核。接收方按需导出同版源码，在可信工程中另行复查。

## 从 0.10 及更早版本接续

旧命题、综述、附件、环境记录和复核报告可直接读取，不必重编或改写。`mathdesk assemble --project P --claim T --prepare` 仍只准备候选稿；请先核对陈述、前提与声明，再决定如何验证。

需要精确类型或公理核查时，作者可另装 `lean-verify@math-research`。以下路径相对于可信的[独立插件](https://github.com/xsoc1/rigorous-open-math-research/tree/mathdesk-v0.11.0/plugins/lean-verify)，不是研究仓库。

| 旧命令 | 作者端入口 |
|---|---|
| `develop` | `python scripts/lean_develop.py`，日常试编直接使用本机 Lean 即可 |
| `evidence` | `python scripts/lean_evidence.py`，历史回执按原版本复查 |
| `submission` | `python scripts/lean_submission.py`，按需指定可信的 `--review-tools` |
| `lean`、`environment`、`assemble --ticket … --output …` | 配套独立工作流时用 `python scripts/lean_project.py` 加原子命令和参数 |

[旧批次与环境接续](https://github.com/xsoc1/rigorous-open-math-research/blob/mathdesk-v0.11.0/plugins/lean-verify/skills/lean-verify/references/v2-development.md#author-side-tools)。这些工具都不是提交的前提。
