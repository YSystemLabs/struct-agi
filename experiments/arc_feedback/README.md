# 关系改写与真实反馈 · F1 至 F7

2026-12-31 至 2027-01-01 · [struct-agi 研究基线 7a38894](https://github.com/YSystemLabs/struct-agi/tree/7a38894a11b22346a3a0f1c98da2eedb27d8879e)。F3 沿用 [D1](../arc_distinctions/README.md) 的切分和 [G3](../arc_growth/README.md) 的网格求解器。所有实验保持独立，未接入默认求解器。

**核心判断**　相对于固定屏幕坐标，改用可见参照能显著提高一步预测。社区组用最近一次经验挑参照已得到大部分收益。用同样的行动预算分别检查视觉先验、历史证据和表达能力。局部拼接能补回部分旧规则无法表达的双点击差异，但误报更多。先读[阶段结论](docs/results.md)，再按[过程与数据](docs/record.md)复核。F1 至 F7 的字母编号只表示本轮内部顺序。

## 无数据检查

从仓库根目录开始，使用 Python 3.12。单元测试不导入外部游戏模块，无需账号、GPU、关卡源码或原始题目。依赖已备齐时跳过安装命令。

```bash
cd experiments/arc_feedback
python3 -m pip install -r requirements.txt
python3 -m unittest -v
```

单元测试包含方法清单检查。完整计分需要本地生成的输出，仓库只保留 [版本清单](reference.json) 与 [结果说明](docs/results.md)。

## 用原始公开来源重新生成结果

在 experiments/arc_feedback 目录运行。先按[数据清单](docs/record.md)准备本地输入。给出仓库根目录，只有 ARC2 定位到 data/training。命令使用本机 Python 执行指定版本的外部环境，建议在无账号凭证、离线的独立环境运行。引擎目录必须直接含 arcengine 包。所有路径均为示意。

```bash
python3 run.py --out /tmp/struct-agi-fresh --jobs 6 \
  --engine /data/ARCEngine \
  --games /data/Schema \
  --community /data/ARC-AGI-3-Training-Data \
  --arc2 /data/ARC-AGI-2/data/training \
  --concept /data/ConceptARC \
  --external /data/arc-dataset-collection
```

## 已有输出的离线复核

每次重跑使用新路径。审计检查 1,042 个文件的字节摘要、预测封存、预算、配对和未见子集，再从记录重新计分。F3 用逐题目标摘要重算计分。本地封存顺序无法提供第三方时间证明。报告生成只依赖完整输出。最后一条用于重建示例，另需原引擎和社区环境。

```bash
python3 run.py --verify /tmp/struct-agi-fresh/evidence
python3 review.py /tmp/struct-agi-fresh/evidence /tmp/struct-agi-fresh/report.html
python3 example.py --engine /data/ARCEngine \
  --community /data/ARC-AGI-3-Training-Data --evidence /tmp/struct-agi-fresh/evidence
```

输出目录还会包含仅供本地使用的静态切分和未散列标签，分发时仅选 evidence 子目录。示例程序从公开初始画面重建 pb01 的第 4 对操作，与 [example.json](docs/example.json) 对照。F3 的跨目录依赖由 [docs/f3.sha256](docs/f3.sha256) 锁定，请保留相邻实验目录的相对位置。

## 实验入口

| 入口 | 研究问题 | 设计 |
|---|---|---|
| clicks.py、explain.py | 同一画面上，下一次点哪里 | [共用协议](docs/plan.md) · [F1](docs/f1.md) |
| trajectory.py、world.py | 真实连续行动能否改善对新轨迹的预测 | [方案](docs/trajectory.md) · [F2](docs/f2.md) |
| grid.py | 预算受限时选哪幅静态示范 | [F3](docs/grid.md) |
| fork.py | 两个实际动作的差别能否预测 | [F4](docs/fork.md) |
| value.py | 穷举第 5 次点击，单次证据值多少 | [F5](docs/value.md) |
| factors.py、crossover.py、capacity.py | 一次经验、重复性、原色条件及候选能力 | [F6](docs/factors.md) · [F6b](docs/contrast.md) · [F6c](docs/capacity.md) |
| local.py、pairs.py | 改变训练量、按点击对齐及局部改写组合 | [F7](docs/local.md) |
| example.py、review.py | 重建样例和 HTML 审阅报告 | docs/example.json、docs/results.md |
| interface.py、community.py、scenes.py | 外部环境适配、重置、合法操作、前缀复放 | environments.json、community.json |
| audit.py、run.py、test_feedback.py | 离线重算、全流程复现与单元测试 | reference.json |
