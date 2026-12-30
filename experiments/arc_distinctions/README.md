# D1　从任务差异构造对象与关系

2026-12-30 · [返回研究总览](../../docs/arc-research.md)

**主结果**　520 道未参与本轮方法选择的 ARC2 训练任务，每题留一对。局部信息答对 35，增加固定对象答对 50，再开放方向和分组关系答对 65。去掉额外分组、保留方向答对 68。主要证据支持生成、组合与选择关系，自动学出最佳对象定义仍有距离。

- 从 [方案](docs/protocol.md)、[确认前冻结的选择](docs/freeze.md) 和 [结果与解释](docs/findings.md) 开始。
- [项目记录](docs/project.md) 交代数据、开发中放弃的路线、修正、成本和待审议项。
- [边界实验](docs/boundary.md)、[事后拆解](docs/followups.md)、[迁移](docs/transfer.md)、[前提检查](docs/guard.md)、[兼容解释](docs/veto.md) 各自单列。只用 D1 主比较作预定判定。
- [条件变化回归测试](test_scope.py) 复现加空白、换色及两者叠加时的预测差异。它只检查程序行为，人工变化没有新增标签。

## 不需要下载数据的检查

以下命令均在本目录运行。安装依赖后即可离线测试，测试同时校验冻结文档和源码。

```bash
python3 -m pip install -r requirements.txt
python3 -m unittest discover -s . -v
```

## 从源数据重新计算

使用 Python 3.12、NumPy 2.3.5、SciPy 1.17.0，版本见 requirements.txt。无需 GPU。复跑只读取本地文件。数据来源、修订和文件清单在 [项目记录](docs/project.md)、[reference.json](reference.json)、[traces.json](traces.json)。在不同科学计算软件版本下，等距离最近邻的顺序有可能变化。

```bash
python3 run.py --arc2 /path/ARC-AGI-2/data/training \
  --concept /path/ConceptARC --traces /path/genesis-eval/arc_practice \
  --out /tmp/arc-d1-fresh --jobs 4
python3 run.py --verify /tmp/arc-d1-fresh
```

输出目录须未存在。--arc2 也接受相同任务的合并 training challenges JSON。--concept 是包含 corpus 的版本库根目录。--traces 可直接指向只含指定十个 JSONL 的目录，按文件内容哈希识别路径。若只需主分析，可省去其余数据。

```bash
python3 split.py /path/ARC-AGI-2/data/training /tmp/d1-input
python3 experiment.py predict /tmp/d1-input/confirm.json /tmp/d1-pred --jobs 4
python3 experiment.py score /tmp/d1-pred /tmp/d1-input/confirm.labels.json /tmp/d1-score.json
```

逐题表和预测摘要在完整运行的输出目录下生成。复核时用 `--verify` 指向该目录，若摘要不同，先检查数据和软件版本并保留差异。

## 最小调用与输出解释

```python
from induce import learn, execute

demos = [
    {"input": [[0,2,0,2,0],[0,0,0,0,0]], "output": [[0,2,3,2,0],[0,0,0,0,0]]},
    {"input": [[0,0,0,0,0],[2,0,0,0,2]], "output": [[0,0,0,0,0],[2,3,3,3,2]]},
]
answer, audit = learn(demos, [[2,0,0,2]], ["full"])["full"]
assert answer == [[2,3,3,2]]
assert execute(audit["program"], [[2,0,0,2]]) == answer
```

program 的内节点为 [条件, 真分支, 假分支]，叶子是复制某字段或 paint 加颜色编号。self 保持原值。splits 依次记录测试、当前像素数、分裂前后用单叶近似时的错误格数。未完整解释演示时返回 None。execute 用于 D1 的常规组，不能解释乱序对照或 D2 的另一套字段。

| 文件 | 责任 |
| --- | --- |
| split.py、exclusions.json | 固定旧题边界，按演示筛选，答案单独保存 |
| observations.py、induce.py | 关系闭包、聚合、远距读取、有限二分、条件程序归纳与独立回放 |
| experiment.py | 并行推断、先落盘后评分、配对检验 |
| crop.py、boundary.py | 旧裁剪诊断、同图不同条件的人工对照 |
| compose.py、robust.py | 任意方向组合、逐对留出压力测试 |
| transfer.py、guard.py、veto.py | 外部样本、换色与密度变化、两种前提处理办法 |
| replay.py | ARC3 按前缀预测下一动作效果摘要 |
| run.py、test_*.py | 复跑、导出、摘要校验与回归测试 |

每个模式只输出一次。推断接口无任务 ID、标准答案、数据集来源或生成规则。新证据只用于当前任务，没有把答案写入跨任务词库。
