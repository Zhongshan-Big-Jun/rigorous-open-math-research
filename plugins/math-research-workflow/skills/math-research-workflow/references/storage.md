# 核验记录的归档与恢复

要腾出本机空间, 先点左上角项目名 → **存储管理**. 这里列的是核验输出和可重建的索引, 不会遍历整台机器. 旧工作区用“分析旧目录”选核验输出的上级目录. 分析目录不会把它登记为研究项目.

## 整理旧目录

例如项目在 `D:/study/project`, 之前的核验放在 `D:/study/runs`. 命令均通过受信任安装包的 `mathdesk` 或 `MathDesk.exe --cli` 执行, 不运行来稿内的同名程序.

```text
mathdesk storage scan --project D:/study/project --source D:/study/runs
mathdesk storage tidy --project D:/study/project --source D:/study/runs --id RUN
mathdesk storage tidy --project D:/study/project --source D:/study/runs --id RUN --confirm TOKEN
```

用盘点返回的 `id` 替换 RUN, 可重复指定. 第二条核对批次、当前证明版本、独立审阅和实际文件, 返回本次预览的 `token`. 只有在操作者明确同意具体选择后, 才将 TOKEN 换成该值并执行第三条. 选择或文件改变时, 重新预览. 工作区路径默认从本机位置文件读取. 指定 `--workspace` 时始终使用同一可信的绝对路径, 不要把接收的资料目录用作自己的工作区.

- **可归档**: 识别完整的整批输出, 在项目的正式登记中找到对应的声明、原件、目标和两份独立报告. 保留旧版要求的两份运行清单或新版的原件和短索引, 以及输入、文稿绑定、日志与编译产物. 不改写清单中的绝对路径.
- **可隔离**: 已确认为本工作区可重建的全文索引. 隔离同盘移动, 不立即释放空间. 下次检索会重建, 可在“归档与恢复”单独确认清空旧缓存.
- **受保护或待辨认**: 运行中、暂缓、未封装、退修、失败、存在其他批次依赖、缺件、失配或无法查明归属. 不清理研究仓中的文件、未提交的工作、未知附件、共享环境、链接及硬链接. 不按文件名、年代或体积推断可删.

只对自己能核对的资料操作. 如果其它工作树、协作者或独立验证器仍使用此目录, 先暂停整理, 将相关项目和批次放在同一盘点范围. 外部工具可能不遵守工作区锁. 文件总大小、所选文件的磁盘分配量和整理期间卷的可用空间变化是三个不同的数; 其它程序也会改变可用空间.

## 恢复与复查

```text
mathdesk storage scan --project D:/study/project
mathdesk storage restore --project D:/study/project --id COPY
mathdesk storage restore --project D:/study/project --id COPY --confirm TOKEN
```

COPY 取自 `history` 的恢复编号, 不是原来的 RUN. 先核对目标位置和剩余空间. 还原只写回原路径, 逐项核对解压后的内容, 不覆盖同名文件. 原路径被占用时先检查现有工作, 不要强行覆盖. 工具中断后在“归档与恢复”选择“处理中断” (`recover`), 按已完成的步骤保留原件或还原现场. 未确认的剩余批次不继续删除.

归档不重新评定数学结论. 读取已交付的证明和独审附录通常无需解压. 如需核对完整运行, 应恢复原位置, 使用原验证器、工具链、输入与搜索路径. 只对**自己信任的本地记录**运行以下命令, 在原版独立验证插件中运行，路径取 `development-result.json` 中每个目标的 `manifest`:

```text
python scripts/lean_evidence.py --manifest MANIFEST
python scripts/lean_evidence.py --manifest MANIFEST --replay --output NEW_DIRECTORY
```

第一条复查已有记录, 第二条在独立新目录重编该目标. 旧验证器用其对应发行版的 `lean_evidence.py`. 源码改变、原有依赖失效、出现新的遮蔽模块、验证器或环境不同都需要另查, 不能用压缩包、恢复成功或索引代替验证.

保留 `storage/archives` 与 `storage/records` 作为一套. 恢复后, 如不需要压缩副本, 可选“核对重复副本” (`deduplicate`), 仅当已恢复的全部原件仍一致才能确认释放. `empty` 只清空隔离缓存. 两种清空操作都不可撤销. 另做完整备份时包括原项目、工作区、核验输出和相应的运行环境. 工作区内含本地路径和可能未发表的原件, 不随 GitHub 交付.

## 新项目和旧环境

日常提交无需建立核验目录：在可信的本地工程中开发，工作树和编译输出各自独立；只读依赖可以共享。Git 只收证明、必要依据、[核验说明和可选源码](author-checks.md)。不要把本机 SDK、缓存、诊断日志或 `.olean` 文件当作交付材料。

旧环境记录仍可在存储管理的“归档策略”中查看。需要接续旧的自管批次、登记或移除环境时，使用独立插件的[项目适配器](https://github.com/xsoc1/rigorous-open-math-research/blob/mathdesk-v0.11.0/plugins/lean-verify/skills/lean-verify/references/v2-development.md#author-side-tools)。原工作区要传同一个 `--workspace`。历史批次的归档条件不变：只处理策略开启后创建并完成登记的同版自管批次，已关闭或不满足条件时保留原件。作者说明不能代替恢复所需的机器记录。
