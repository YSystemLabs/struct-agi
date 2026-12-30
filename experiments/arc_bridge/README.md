# ARC2 与 ARC3 的可撤销重写实验

[返回研究总览](../../docs/arc-research.md)

本实验检验两个问题。有限观察上给出相同结果的程序，能否暂时共用一个代表？原有语言无法生成候选时，能否组合已有操作补足缺口？

基于 [struct-agi 主线 b95d315](https://github.com/YSystemLabs/struct-agi/tree/b95d3155abcf01b00d14d7871941222bacfdd9ac)，参考 [交互分支的可组合信息论 v0.4](https://github.com/YSystemLabs/struct-agi/blob/f827a050d10095d8875e9bc031ee2c9e6b6a10ac/docs/draft/可组合信息论.md) 第 8、9、11、13 节。沿用 lcos-r 里限制等价判定范围、保留回退路径的思路。未替换 v0.9，也没有修改原实验的结论。程序语言和候选成本均由人指定，当前实验只自动组合、筛选与重分组。

## 快速检查

从仓库根目录运行，测试环境为 Python 3.12。单元测试、ARC2 和录像回放只用标准库。所有入口都读取本地文件，不会提交结果。

```bash
D=experiments/arc_bridge
python3 -m unittest discover -s "$D" -v
python3 "$D/arc2.py" --predict request.json --output answer.json
```

单次推断示例可保存为 `request.json`。结果的 `outputs` 最多两个，选择器失败的槽位为 `null`，无候选为 `[]`。本例的第一项为 `[[1,4],[4,4]]`。

```json
{
  "train": [{"input": [[4,4,2,4,1],[4,4,2,4,4]], "output": [[4,1],[4,4]]}],
  "input": [[1,4,2,4,4],[4,4,2,4,4]]
}
```

## 复现数据

[snapshot.json](snapshot.json) 记录仓库版本、10 份录像的相对路径与 SHA-256、7 项完整结果的规范化 JSON 摘要。外部源码和数据按清单在本地准备。按需准备以下本地目录，可单独运行任意一组检查。

| 环境变量 | 对应来源与内容 |
| --- | --- |
| ARC2 | [ARC-AGI-2](https://github.com/arcprize/ARC-AGI-2/tree/f3283f727488ad98fe575ea6a5ac981e4a188e49) 的 data/training，仅需附录 A 中的 16 道主组和 9 道保留题 |
| LOGS | [genesis-eval](https://github.com/MindyRenee/genesis-eval/tree/eb8509a57abd723fb90aab0170eaea1605ec3ae1) 根目录，按清单保留录像的相对路径 |
| ENGINE | [官方 ARCEngine](https://github.com/arcprize/ARCEngine/tree/90db4722e5bbc71441cb7fd6956deb2042410211) 根目录，需要 NumPy 和 Pydantic 2，版本见其 pyproject.toml |
| TOOLKIT | [官方工具包](https://github.com/arcprize/ARC-AGI/tree/f2e6fee26aba92243cf768a01c8e9f08b8579a31) 根目录，仅导入 test_environment_files/game1 下的 BT11 测试环境 |

```bash
D=experiments/arc_bridge
python3 "$D/verify.py" --arc2 "$ARC2"
python3 "$D/verify.py" --replays "$LOGS"
PYTHONPATH="$ENGINE:$TOOLKIT" python3 "$D/verify.py" --fixture
```

若需逐折、逐条录像和逐个动作顺序的结果，用下列命令写入新文件。回放示例中的路径替换成要分析的本地录像，可传入多份文件。

```bash
python3 "$D/arc2.py" --data "$ARC2" --output primary.json
python3 "$D/arc2.py" --data "$ARC2" --cohort reserve --output reserve.json
python3 "$D/arc3.py" recording.jsonl --warmup 8 --output replay.json
PYTHONPATH="$ENGINE:$TOOLKIT" python3 "$D/control.py" --output control.json
```

## 统计口径与实测结果

[rewrite.py](rewrite.py) 用观察序列给候选程序分组。分组保留所有成员，新增观察只能细分已有组。给定候选探测，优先选择能区分最多组内程序对的那一个。每步仍需计算候选预测，没有据此声称节省运行时间。

[arc2.py](arc2.py) 对训练示例逐一留出。原 v0.9 的候选模板、成本、排序与参数网格保持一致。两条合并对照在主组共 122 个方法与折的组合上，首选名称和命中均与原脚本一致。保留组只做独立诊断，全部属于裁剪家族，包括仅 2 个示例的题。未使用任何 test 对或 evaluation 数据。主组用于分析失败和设计规则，存在选择偏差。

| 输出字段 | 方案 | 主组命中 / 61 | 保留命中 / 31 |
| --- | --- | ---: | ---: |
| multi | 原多预序，首选 | 21 | 13 |
| multi_split | 移除同色合并，首选 | 17 | 12 |
| multi_two | 原排名前两项 | 21 | 13 |
| wide_query | 原前 16，按查询输出去重，至多两项 | 23 | 13 |
| train_only | 原前 8 与细分前 8 交替，按训练预测去重，至多两项 | 23 | 13 |
| one_probe | 上一行再选一次补边、镜像或擦除探测 | 23 | 13 |
| extend | 原首选，空候选时启用裁剪组合 | 26 | 18 |
| extend_two | wide_query，空候选时启用裁剪组合 | 28 | 18 |

[crop.py](crop.py) 组合背景、忽略内部颜色的四连通区域、唯一极值与外框裁剪。候选依次尝试面积、颜色种类、非众数像素数、全局最稀有和最常见颜色的像素数。仅接受完整解释其余训练示例、且在查询上可执行的规则。固定优先级打破规则间平局。若对象极值并列，该规则弃权。原候选存在时保持首选，因此零回退来自调用条件。

[arc3.py](arc3.py) 按[官方录像格式](https://docs.arcprize.org/tools/recordings)读取每条记录的末帧。已知上帧与实际动作，先预测，再读新帧更新。目标为关卡增量、终止状态和改变像素的有向颜色对计数。保留点击坐标。每份录像重建记忆，RESET 清除上一步效果，不跨重置计分。采用 21 种固定预测器，按此前累计错误数加复杂度选择。平局按固定顺序处理。只读回放中，对合法简单动作的探测建议不会被执行。

10 份公开回放覆盖 ls20 和 bt11，选择所列仓库 arc_practice 下两款环境中 30,000 到 3,000,000 字节的 JSONL。5 种基础预测器答对 721/959，增加 16 种颜色接触特征且维持可拆分组后为 744/959。全保留模型与可拆分组给出同一选择。在 8、16、32、64 步后一次性删除同组其他模型分别为 557、692、737、741。保留 5 种基础预测器的第 8 步删除对照为 721，说明早删基础预测器会夸大优势。录像步数有相关性，指标只反映效果摘要预测。

[control.py](control.py) 单独做交互对照。按长度枚举 1 至 3 个简单动作的循环。过关后，迁移组将成功前缀压缩为最短周期，在下一关优先尝试。失败则撤销并换候选。两组对 5 关的正反枚举顺序穷举 32 种组合，每次最多调用 192 次，计入全部 RESET。两组均为 32/32 完成，平均调用从 111.5 降至 75.5。该测试环境各关重复同一规律，固定重复一次成功动作也能解决，不能证明复杂策略迁移。

以上均为探索性结果，不构成 ARC Prize 评测成绩。
