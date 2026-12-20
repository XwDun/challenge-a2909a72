# 实测材料（evaluation）

本目录保存 `source-bound-literature-retrieval`（源约束文献检索）Skill 在
**北大专场学术效率赛 · 学术文献检索（challenge-a2909a72）** 中的实测记录。

## 结论先行

| 项目 | 结果 |
|---|---|
| 参赛版本 | v1.4.0（本仓库 `attempt-154235` 标签对应提交） |
| 参评 Attempt ID | **154235** |
| 平台独立评测 | **77.00 / 100**（Harbor 外部评测器，3 个固定案例 × 3 次重复，DeepSeek Harness） |
| 历史提交 | 6 次有效评分：64.33、72.67、64.67、63.67、72.33、**77.00** |
| 同题公开分布（查分时） | 前 100 名区间 70.33–80，中位数 73.67，P25 72，P75 76 |

平台评测分数由 `playground` 命令行读取 `https://play.bohrium.com/api/attempts/<id>`
得到，原始返回中的 `scoringDetails` 字段为
`{"harbor_reward":0.77,"playground_score":77.00,"source":"harbor_worker","total_score":77.00,"trace_factor":1}`。

## 文件说明

| 文件 | 内容 | 性质 |
|---|---|---|
| `attempts.md` | 全部 8 次提交的时间、版本、分数、预检结论 | 平台记录 |
| `local_regression_tests.txt` | 本地回归测试 T1–T8 的原始输出 | 本地实测 |
| `demo_run.txt` | 在合成示例案例上的完整运行输出 | 本地实测 |
| `selfcheck.txt` | 结果与示例 `output_contract` 的字段核对 | 本地实测 |
| `example_result.json` | 上述示例运行的 `result.json` 原件 | 本地实测 |

## 关于对照

- 平台会在相同案例上同时运行基础 Agent 与加载 Skill 的 Agent，但**对照结果（白板）不对参赛者公开**，
  因此本目录不包含基础 Agent 的分数，也不做任何推算。
- `scripts/litsearch.py baseline` 提供一个单查询 BM25 基线，可在同一案例上生成对照结果，
  但它不是平台的基础 Agent 运行，两者不可混用。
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
