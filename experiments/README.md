# experiments

本目录用于放置带协议文档、附表配置和结果产物的实验包，而不是一般性的工程脚本。

- 每个实验包应有明确的理论源文件、冻结的附表配置、实现代码与结果产物。
- 当前已整理的 [multi_preorder_minimal_validation](multi_preorder_minimal_validation/多预序对象发现最小验证实验.md) 是理论启发的探索性最小验证包，用于筛选多预序对象发现路线是否值得继续推进；它尚不应视为主理论的正式 Phase A 实验包。
- 该实验包当前还包含一份独立的叙述性结果报告：[multi_preorder_minimal_validation/多预序对象发现最小验证实验报告-0v1.md](multi_preorder_minimal_validation/多预序对象发现最小验证实验报告-0v1.md)，用于固定 canonical rerun 的结论口径。
- [softWTA_softHebb_minimal_validation](softWTA_softHebb_minimal_validation/SoftWTA%20关系原型发现最小验证实验.md) 记录并行自动对象发现路线的分层最小验证草案；当前仍属于工作中探索文档，不是冻结实验包，也没有 canonical report/manifest 要求。
- 对已经冻结协议的实验包，结果产物应收敛到单一 canonical report，并配套 provenance manifest；避免同一版本号下并列保留多个不同命名的“正式结果”文件。
- `phase1/scripts/` 继续保留工程工具、阶段性辅助脚本与并行探索路线；并非所有脚本目录内容都具有正式实验规范地位。


## 第一阶段 ARC 研究

[研究原则与复现入口](../docs/arc-research.md) 说明样本之间的关系、评分口径和后续问题。每轮只维护一份结果说明，对应的版本清单保存数据来源和复跑摘要。

| 实验 | 结果说明 | 版本清单 |
| --- | --- | --- |
| 可撤销重写与交互对照 | [Bridge](arc_bridge/README.md) | [snapshot.json](arc_bridge/snapshot.json) |
| 组合概念能否跨题迁移 | [P1 与 E1](arc_concept_discovery/docs/results.md) | [reference.json](arc_concept_discovery/reference.json) |
| 对象、远距关系与适用条件 | [D1 与后续诊断](arc_distinctions/docs/findings.md) | [reference.json](arc_distinctions/reference.json) |
| 关系生成、解释分歧与规则修复 | [G3 至 A10](arc_growth/docs/results.md) | [reference.json](arc_growth/reference.json) |
| 真实反馈、相对改写与双动作检验 | [F1 至 F7](arc_feedback/docs/results.md) | [reference.json](arc_feedback/reference.json) |

从仓库根目录执行 `python3 experiments/check_arc.py`，检查五组实验的样本边界、数据版本、冻结文件和单元测试。离线检查只需要 [NumPy 与 SciPy](arc_distinctions/requirements.txt)。实际运行交互环境还需要 [F1 至 F7 的依赖](arc_feedback/requirements.txt)和固定版本的本地输入。

已有完整输出时，可传入 `--growth-evidence` 或 `--feedback-evidence`，各自指向对应实验生成的 evidence 目录。两个选项可同时使用。原始题库、环境脚本、逐题输出和报告副本均留在仓库之外。
