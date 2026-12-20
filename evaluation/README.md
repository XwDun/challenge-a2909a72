# 实测材料（evaluation）

本目录保存 `source-bound-literature-retrieval`（源约束文献检索）Skill 在
**北大专场学术效率赛 · 学术文献检索（challenge-a2909a72）** 中的实测记录。

## 结论先行

| 项目 | 结果 |
|---|---|
| 参评版本 | v1.5.0（Attempt 172726，本仓库 `v1.5.0` 标签） |
| 上一版 | v1.4.0（Attempt 154235，本仓库 `attempt-154235` 标签） |
| 平台独立评测 | **80.00 / 100**（Harbor 外部评测器，3 个固定案例 × 3 次重复，DeepSeek Harness） |
| 历史提交 | 7 次有效评分：64.33、72.67、64.67、63.67、72.33、77.00、**80.00** |
| 同题公开分布（查分时） | 前 100 名区间 70.33–80，中位数 73.67，P25 72，P75 76 |
| 真实检索任务 | `tasks/perovskite-passivation/`（100 条真实记录）：10/10 可回查，对照见 `perovskite-task.md` |

平台评测分数由 `playground` 命令行读取 `https://play.bohrium.com/api/attempts/<id>`
得到。参评 Attempt 172726 的 `scoringDetails` 为
`{"harbor_reward":0.8,"playground_score":80,"source":"harbor_worker","total_score":80}`；
上一版 154235 为 `{"harbor_reward":0.77,"playground_score":77.00,"total_score":77.00}`。

## 文件说明

| 文件 | 内容 | 性质 |
|---|---|---|
| `attempts.md` | 全部 9 次提交的时间、版本、分数、预检结论 | 平台记录 |
| `perovskite-task.md` | 真实检索任务（100 条真实记录）的设置、计数与对照 | 本地实测 |
| `perovskite_task_run.txt` | 该任务 run / verify / baseline 三条命令的原始输出 | 本地实测 |
| `local_regression_tests.txt` | 本地回归测试 T1–T8 的原始输出 | 本地实测 |
| `demo_run.txt` | 在合成示例案例上的完整运行输出 | 本地实测 |
| `selfcheck.txt` | 结果与示例 `output_contract` 的字段核对 | 本地实测 |
| `example_result.json` | 上述示例运行的 `result.json` 原件 | 本地实测 |

## 关于对照

- 平台会在相同案例上同时运行基础 Agent 与加载 Skill 的 Agent，但**对照结果（白板）不对参赛者公开**，
  因此本目录不包含基础 Agent 的分数，也不做任何推算。
- `tools/baseline_naive.py` 在真实任务上给出了"不加载 Skill"的直接做法：同一份 100 条记录，
  中文原句 0 命中；翻成英文关键词并按年份过滤后得 69 条（含 6 条重复 DOI），按接口顺序取前 10，
  全部来自 Crossref，0 条带出处。这是检索基线，不是 LLM 基础 Agent 的运行。
- `scripts/litsearch.py baseline` 提供单查询 BM25 基线，可在同一案例上生成对照结果，
  与上面的裸检索一样，都不能当作平台的基础 Agent 成绩。
- 示例案例（`examples/`）为合成数据，DOI 前缀 `10.5555`，**不是官方案例结果**，
  仅用于验证接口与可复现性。

## 复现

```bash
cd <repo>
python3 scripts/litsearch.py demo --out /tmp/demo          # 合成示例
python3 scripts/litsearch.py selfcheck \
  --case examples/example_case.json --result /tmp/demo/result.json
```

回归测试脚本在开发目录中维护（`lit_tests.py`，T1–T8，覆盖空语料、契约映射、
跨源去重、确定性、PDF、1500 条规模、部分结果等），原始输出见
`local_regression_tests.txt`。
