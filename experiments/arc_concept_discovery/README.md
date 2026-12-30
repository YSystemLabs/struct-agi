# ARC2 自动概念发现 · P1 与 E1

[返回研究总览](../../docs/arc-research.md)

**阶段结论**　生成过目标表达式，按任务支持频次选择时没有保留它。新 ARC2 题上的迁移检验未通过。事后按新增解释能力筛选能保留目标，在同分布合成题中有收益。保留实验，暂不接入主求解器。

本目录可独立运行。依赖 Python 3.12 标准库。上游基线为 [YSystemLabs/struct-agi b95d315](https://github.com/YSystemLabs/struct-agi/tree/b95d3155abcf01b00d14d7871941222bacfdd9ac)。本轮专门研究 ARC2，可独立于 Bridge 运行。

## 实验入口

1. [实验协议](docs/protocol.md) 在新增题目载入前固定。主分析记为 P1。
2. [结果与局限](docs/results.md) 说明指标、入库证据、成本账本和后续建议。
3. [事后诊断方案](docs/exploratory.md) 仅在主结果揭盲后制定，记为 E1。
4. [项目记录](docs/project.md) 给出数据来源、决策和复核路径。
5. [reference.json](reference.json) 锁定十个证据文件的规范化摘要。这些文件由完整复跑在输出目录生成。

## 不需要下载数据的检查

以下命令均在本目录运行。测试会检查两份冻结协议。

```bash
python3 -m unittest discover -s . -v
```

## 本地完整复跑

使用 [ARC-AGI-2 指定快照](https://github.com/arcprize/ARC-AGI-2/tree/f3283f727488ad98fe575ea6a5ac981e4a188e49/data/training) 中完整的 data/training 目录，或相同版本的 1000 题 training challenges 合并 JSON。程序仅读每题 train 对。输出目录必须是新目录，避免覆盖旧结果。本地运行无需联网。未分发原始网格或任何测试答案。

```bash
python3 run.py --training /path/to/ARC-AGI-2/data/training --out /tmp/arc-p1-run
python3 run.py --verify-only /tmp/arc-p1-run
```

若出现 mismatch，请检查实际版本和文件摘要，保留差异。不要用新文件覆盖 reference.json 或在相同方案下调整门槛。核验摘要由对 JSON 键排序、采用紧凑分隔符、按 UTF-8 编码后的 SHA-256 计算。报告数值为展示舍入。CSV 使用带 BOM 的 UTF-8。新目录含分离的提示与评分文件，属于本地工作数据，勿提交。

## 代码地图

| 文件 | 职责 |
| --- | --- |
| prepare_arc.py、legacy_ids.json | 旧题边界、筛选、去重审计、封存最后一个输出 |
| language.py | 分割、区域统计、组合语法、规则执行。无数据集标识或目标表达式 |
| discover.py | 用 25 个旧任务投票，得到冻结候选顺序 |
| reference.py | 单独的人工基线及目标消融标识，发现程序不导入该模块 |
| predict.py | 只接收示例和查询输入，输出首个可执行候选、尝试位置和预测网格摘要 |
| make_control.py | 控制实验的数据生成与真值。求解器不导入 |
| score.py | 以封存预测做精确匹配、分组与配对计数 |
| explore.py | E1 新增覆盖、逐题剔除、切分上限及追加种子 |
| run.py、test_study.py | 串联、复现、导出及自动测试 |

## 数值解释

`count(color)` 表示区域中正频次颜色的种数，`min(color)` 表示最少见颜色的像素数，`max(color)` 为主色的像素数，`sum(color)` 为面积。行列也按同一方法聚合。减法只保留字典序的一个方向，配合最大或最小选择即可翻转。任何方向上的并列极值都使该程序弃权。候选选择只依赖演示匹配和查询可执行性。无答案也保留在分母中。

代码和报告只提供研究结果。改变数据、选择标准或合成分布均应另开版本评测。
