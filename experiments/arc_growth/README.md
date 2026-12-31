# ARC 第一阶段 · 关系的生成、定位与失效

2026-12-30 至 2026-12-31。基线为 [struct-agi 的独立研究分支提交 7a38894](https://github.com/YSystemLabs/struct-agi/tree/7a38894a11b22346a3a0f1c98da2eedb27d8879e)。本目录与既有求解器隔离，无网络写入、游戏操作或调度。

**阶段判断**　受控环境下可以从反例收紧关系范围，主动选择样例也有增益。新自然题上，扩展顺序没有显著提高首选解题率。ARC3 在同游戏换关后，保留大部分旧程序并单独修复某个颜色变化的位置和范围，三个旧录像片段中 203/240 步整帧正确。只学习历史修改行也能得到逐帧相同的结果。单点干预显示这两种解释各有前提。

- [结果、失败与决定](docs/results.md) 汇总主检验、范围推理、一次反馈、位置对照及干预。
- [研究记录](docs/record.md) 列出先后顺序、数据许可边界、实现假设和后续判定标准。
- G3 的[取样与判据](docs/protocol.md)、[定型及预算](docs/freeze.md)和 G4 的[区间推理](docs/interval.md)分开冻结。
- [复查和主动选择](docs/followup.md)、[跨录像](docs/reuse.md)、[整帧](docs/render.md)、[单条重写](docs/adapt.md)、[重新分组](docs/regroup.md)、[位置对照](docs/position.md)、[扰动](docs/stress.md)及[追加位置](docs/inside.md)均为后续研究记录。

## 本地复核

从仓库根目录执行。推荐 Python 3.12.16，依赖为 NumPy 与 SciPy。没有用 GPU。所有实验的原始数据须由使用者在本地持有，脚本只读源数据。结果目录必须是新路径。仓库不包含原始数据、录像和逐题输出。

```bash
cd experiments/arc_growth
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s . -v
```

下面第一条命令只运行受控机制实验。加上 `--traces` 可以复查 ARC3 录像。第二条命令生成全套记录，第三条检查 39 份预测、评分及明细的文件摘要、预测封存和分组汇总。已有完整输出时可直接执行第三条。

```bash
python3 run.py --out /tmp/arc-growth-lab --jobs 4

python3 run.py --out /tmp/arc-growth-full --jobs 7 \
  --arc2 /data/ARC-AGI-2/data/training \
  --concept /data/ConceptARC \
  --external /data/arc-dataset-collection \
  --traces /data/genesis-eval/arc_practice
python3 run.py --verify /tmp/arc-growth-full/evidence
```

实际行动实验见 [F1 至 F7](../arc_feedback/README.md)。

完整流程在输出目录另外保存演示、留出标签和分割清单。只向人分发结果时避免公开这些输入。数据必须与 [reference.json](reference.json) 所列版本一致。三个网格库也接受以原文件标识为键、train 列表为值的合并 JSON。外部库以 dataset 开头的相对路径作键，须保留原始训练对上的 id 以核对封存摘要。求解前会去除 id。ARC3 按相邻目录 arc_distinctions/traces.json 的内容哈希精确匹配。

## 工程索引

| 入口 | 功能 |
| --- | --- |
| panels、lab、synthetic | 从训练对建面板，独立生成受控真值 |
| relation、search、guards、program | 生成候选关系、提议排序、条件程序与回放 |
| forecast、score | 预测封存及独立评分，比较预算与轮换稳定性 |
| interval、oracle、scope、repeat | 关系上下界、队列真值、主动观测和同密度复验 |
| acquire | 旧自然题上选择第二幅演示 |
| consensus、reuse、render | 单段先预测再更新、跨录像、相对模板整帧改写 |
| adapt、regroup、position | 一步修正、诱导对象范围、历史行和矩形对照 |
| stress、inside | 对原输入和目标同步添加一个约定静止的点 |
| ask、relative | [自动找区分点](docs/ask.md)、[用不同参照物迁移提问](docs/relative.md) |
| run、audit、test_growth | 复跑、逐层交叉检查及微型穷举测试 |

完整证据的 output 目录含逐题 CSV、带程序和预测哈希的 JSON、各分组得分及轮换稳定性。scope 存 G4、复验与 ARC3 的逐步材料。acquire 存 G5。G3 程序条件使用字段名与阈值，叶子为复制字段、原地保留或涂色。G4 的低位从前景点行优先次序的首点开始，方向编号对应 interval.AXES。A3 下游用 16×旧色+新色编码变化，原点 4×颜色+角编号。帧哈希为按行展开的 uint8 字节的 SHA-256。
