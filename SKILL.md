---
name: source-bound-literature-retrieval
description: 面向开放学术文献的检索、筛选与证据留存 Skill。给定一个研究问题和随附语料（Crossref / Europe PMC / OpenAlex 响应、PDF、CSV、BibTeX、RIS、JSON/JSONL 记录、引文图），产出带来源定位、逐条相关性证据、查询计划、去重记录与覆盖/遗漏说明的候选文献集。当任务涉及“找文献、文献综述、系统综述初筛、检索式设计、关键词扩展、跨库去重、引文追踪、literature search、systematic review screening、citation chasing”时使用。不适用于单篇论文精读、全文翻译或写作润色。
---

# Source-bound literature retrieval

本 Skill 把“帮我找相关文献”变成一次可复核的检索：先读清楚案例给了什么，再在**案例自带语料**上做多轮检索与排序，最后输出每一条都能回溯到原始文件位置的候选集。它不凭记忆列文献，也不补造 DOI。

**只需记住一句：** 运行 `python3 <SKILL_DIR>/scripts/run_case.py`。它会自动读取 `/input/case.json`、把完整结果写到 `/app/output/result.json`；随后用 `python3 <SKILL_DIR>/scripts/litsearch.py selfcheck --case /input/case.json --result /app/output/result.json` 核对契约字段。`SKILL_DIR` 的定位见第 2 节。

**三条硬性规则（不得绕过）：**

1. 唯一可接受的交付物是脚本写出的 `/app/output/result.json`。不要手写文献列表顶替它。
2. 每条候选必须带 `source_locator`（文件 + JSON 指针）或 `doi`；查不到的字段留空，不要补造。
3. 脚本报错时先读 `run_manifest.json` 的 `corpus_stats.errors` 并与第 7 节对照修复后重跑；仍失败才输出 `status=partial`／`empty` 并写明原因。

## 1. 适用与不适用

适用：

- 给定研究问题，需要在开放学术语料中召回、排序、筛选文献；
- 语料是 Crossref / Europe PMC / OpenAlex / Semantic Scholar 的响应快照，或 PDF、CSV、BibTeX、RIS、JSONL 记录；
- 需要保留查询计划、逐条匹配依据、去重与遗漏说明，供他人复核；
- 需要跨语言（中英）术语扩展、缩写展开、多轮查询与引文图扩展。

不适用：单篇论文精读、全文翻译、写作润色、资料库整理；也不用于绕过付费墙或未授权抓取。

## 2. 快速开始（最常见的一条命令）

```bash
SKILL_DIR=/skills/weekly-skill          # 评测环境中的安装位置
python3 "$SKILL_DIR/scripts/run_case.py"   # 无参数：读 /input/case.json，写 /app/output/result.json
```

等价写法（需要自定义路径时）：

```bash
python3 "$SKILL_DIR/scripts/litsearch.py" run --case /input/case.json --out /app/output
```

日常使用（没有 `case.json`，只有一个问题和一文件夹材料时）：

```bash
python3 "$SKILL_DIR/scripts/litsearch.py" ask \
  --question "钙钛矿太阳电池界面钝化与稳定性，2019–2024 年有哪些关键论文？" \
  --roots ./materials --out ./out --top-k 10
```

`ask` 会按语义解析问题里的年份、top-k 等限定，在 `--roots` 指向的文件夹（JSON、CSV、BibTeX、RIS、PDF、HTML、JATS 等）上完成同样的检索、去重、排序与证据抽取，输出同样结构的 `result.json`。

若 Skill 不在 `/skills/weekly-skill`，先定位（常见的三个位置都查一遍）：

```bash
SKILL_DIR=""
for d in /skills/weekly-skill /app/submission /app/skills/weekly-skill "$(pwd)"; do
  [ -f "$d/SKILL.md" ] && SKILL_DIR="$d" && break
done
[ -n "$SKILL_DIR" ] || SKILL_DIR=$(dirname "$(dirname "$(find / -name litsearch.py -path '*scripts*' 2>/dev/null | head -n 1)")")
```

`python3` 不存在时改用 `python`。脚本只依赖 Python 标准库；PDF 文本优先用 `pdftotext`，其次 `pypdf`，都不可用时会明确报告而不是静默跳过。

## 3. 必须遵守的工作流

1. **先看案例，不要先写答案。** 运行
   `python3 "$SKILL_DIR/scripts/litsearch.py" probe --case /input/case.json`
   它会打印案例的真实字段：研究问题、约束、`output_contract` 字段、语料文件与可解析记录数。若记录数为 0，先检查 `/input` 下是否有 PDF、JSON、CSV 等材料，并在回复中说明。
2. **一次运行产出全部结果。**
   `python3 "$SKILL_DIR/scripts/litsearch.py" run --case /input/case.json --out /app/output`
   脚本会写 `result.json`、`report.md`、`queries.jsonl`、`evidence/records.jsonl`、`evidence/screening.csv`、`evidence/corpus_index.json`、`run_manifest.json`。
3. **只读摘要，不要整份打印。** 终端摘要已包含案例号、候选数、前 8 条与不确定性。需要细节时读 `report.md`（≤ 数百行），不要整份输出 `result.json`。
4. **核对输出契约。**
   `python3 "$SKILL_DIR/scripts/litsearch.py" selfcheck --case /input/case.json --result /app/output/result.json`
   返回 `ok: true` 才算完成；`unmapped_fields` 中的字段在 `result.json` 里是 `null`，这是“本案例没有该信息”的诚实表示，不要编造填充。
5. **补充案例特有字段（仅当契约要求且脚本未覆盖）。** 在 `result.json` 顶层追加，保持已有字段不变；新增内容必须来自语料或运行记录。
6. **汇报。** 向用户说明：返回了多少条、覆盖了哪些子问题、哪些没覆盖、哪些元数据缺失、是否有无法解析的文件。

## 4. 输入

| 输入 | 说明 |
|---|---|
| `/input/case.json` | 必需。研究问题、约束、`output_contract`、材料清单；字段名可能不同，脚本按语义识别 |
| `/input/task.md` | 可选。任务说明；脚本不依赖它，但 agent 应读一遍以理解约束 |
| 随附语料 | 与 `case.json` 同目录或 `case.json` 中声明的路径：PDF、JSON/JSONL、CSV/TSV、BibTeX、RIS、XML、TXT/MD |
| 引文图 | 可选。`reference_graph` / `citation_graph` / `graph`，含 `nodes` + `edges`，或 `references` / `cited_by` 映射 |

约束识别：`top_k`、年份范围、语言、`facets` / `must_cover` 均会被读取；题面里写的 “2019-2025”“近五年”“top 10” 也会被解析。命令行 `--top-k` 优先级最高。

## 5. 输出

`/app/output/result.json`（主结果）关键字段：

| 字段 | 内容 |
|---|---|
| `case_id` / `status` | 案例标识；`completed` / `partial` / `empty` |
| `research_question` | 识别到的研究问题及其在 `case.json` 中的位置 |
| `query_plan` | 基础词、扩展词、facet、实际执行的每一轮查询与命中数 |
| `candidates`（同 `results`、`ranked_results`） | 排序后的候选：标题、作者、年份、期刊、DOI、摘要、来源定位、分数、**逐条相关性证据** |
| `ranked_all` | 前 200 条的紧凑排序，便于按任意 k 复核 P@k / R@k |
| `evidence` | 查询日志、记录表、筛选表的文件指针 |
| `deduplication` | 合并条数、合并原因、来源优先级 |
| `coverage` | 每个子问题是否被覆盖、最佳排名、缺口 |
| `uncertainty` / `limitations` | 空结果、缺失元数据、PDF 解析失败、语料边界等 |
| `criteria` / `confidence` | 纳入/排除/排序规则；启发式置信度（非统计区间） |
| `contract_report` | 契约字段的填充情况与 `unmapped_fields` |

每条候选的 `relevance_evidence` 含：命中的查询词、命中字段（title/abstract/keywords）、覆盖的 facet、比分项，以及一段**逐字引用**（来自标题或摘要），评审可据此复核。

## 6. 硬性规则

- **不编造文献。** 只输出语料中真实出现、或 live 检索真实返回的记录。没有 DOI 就留空，不猜。
- **不编造元数据。** 作者、年份、期刊缺失时置空并在 `metadata.missing` 标注。
- **不隐瞒失败。** 空结果、解析失败、接口不可达写入 `status` / `uncertainty` / `sources_status`。
- **不把示例当答案。** `examples/` 中的数据是合成示例（DOI 前缀 `10.5555`），不得作为正式案例结果提交。
- **不覆盖已有产物。** 重跑写同一目录会原子替换 `result.json`；如需保留，先复制到别处。

## 7. 异常处理

| 情况 | 脚本行为 | agent 应做什么 |
|---|---|---|
| `case.json` 缺失或不是 JSON | 退出码 1，打印原因 | 检查 `/input`，向用户报告缺失，不要凭空作答 |
| 语料为 0 条记录 | 仍写 `result.json`，`status=empty` | 报告“未找到可用记录”，列出已扫描文件 |
| PDF 无文本层 | `run.corpus_stats.errors` 记录 `pdf_text_unavailable` | 先用环境自带的 PDF 取文工具把该 PDF 导出为同名 `.txt`（放在 PDF 同目录），再重跑一次；仍失败才在结果里标注该文件不可解析，说明覆盖范围受影响，不要根据文件名猜内容 |
| 字段名与预期不同 | `probe` 输出真实字段，脚本按同义词匹配 | 若仍缺关键字段，把 `output_contract` 原文附在结果中 |
| `output_contract` 有脚本没有的字段 | 输出 `null` 并列入 `unmapped_fields` | 明确告知用户该字段无数据，不要补造 |
| live API 不可达 / 限流 | 单次探测后转离线，记录状态 | 说明召回受语料边界限制 |
| 问题与语料语言不匹配 | `vocabulary_match_degraded=true`，退化为元数据/时效排序 | 明确标注低置信，不要声称完成了语义检索 |
| 语料混入期号封面、勘误（如标题含 `(Adv. Mater. Interfaces 9/2021)` 且无摘要） | 自动排除，原因写入 `screening`（`issue cover / erratum record`） | 无需处理；如被问起，可在 `screening` 中核对 |

退出码：`0` 成功（含诚实的空结果）；`1` 未预期错误；`2` 仅在 `--strict` 且结果为空时。

如果脚本根本无法启动（Python 缺失、路径被限制），按顺序尝试：`python3` → `python` → `python3 -m scripts.litsearch`（在 Skill 根目录下）。三者都失败时，写一份最小 `result.json`，如实记录 `status: "failed"`、失败原因、已扫描到的文件与记录数；**不要**用记忆中的文献填充结果。

## 8. 与基础 Agent 的差异（可复核）

- 基础 Agent 通常一次性给出一段“看起来像结果”的文字；本 Skill 产出的是带文件指针和逐字引用的结构化记录，评审可逐条打开核对。
- 查询计划、扩展词、每轮命中数都写入 `queries.jsonl`；排序分项写入每条候选的 `score_components`。
- 相同输入重复运行得到字节一致的 `result.json`，三次重复评测可直接比对。
- 可用 `litsearch baseline` 在同一语料上生成“单轮查询、无扩展”的对照排序，供复核者比较差异（该命令不计算 P@k / R@k，因为本 Skill 没有金标准）。

## 9. 常用参数

```bash
--case PATH          # 默认 /input/case.json，其次 ./case.json
--out DIR            # 默认 /app/output（存在 /app 时），否则 ./output
--top-k N            # 覆盖案例约束
--live auto|on|off   # 默认 auto：仅当案例语料 <5 条记录时才联网
--live-budget SEC    # 单案例联网预算，默认 45 秒
--roots DIR ...      # 额外语料目录
--glossary PATH      # 自定义术语表（默认 assets/glossary.json）

# ask 子命令（无需 case.json）
litsearch.py ask --question "..." --roots DIR [DIR ...] --out DIR --top-k N
```

默认 `auto` 的理由：本题案例是 source-bound，随附语料就是检索范围；联网只作为“案例几乎没给材料”时的兜底。正式评测中不建议改成 `on`，否则会引入语料外记录、稀释精确率。

## 10. 资源与依赖

- `scripts/litsearch.py` 及各 `lit_*.py`：检索、去重、契约映射、报告生成；仅标准库。
- `assets/glossary.json`：约 150 组中英术语/缩写对照，用于跨语言扩展；可增删。
- `references/`：方法、接口、运维、评测说明。
- `examples/`：合成示例案例与示例输出（非正式答案）。
- 外部工具：`pdftotext`（poppler）或 `pypdf`，二者都缺失时 PDF 会被标记为不可解析。
- 版本：1.5.0（结果 schema 1.0.0）；Python ≥ 3.9。

## 11. 自查清单（提交前）

- [ ] `probe` 看到的语料记录数 > 0，或已明确报告为空；
- [ ] `selfcheck` 返回 `ok: true`；
- [ ] `result.json` 有 `case_id`、`status`、`query_plan`、`candidates`、`evidence`、`uncertainty`；
- [ ] 每条候选有 `source_locator` 与 `relevance_evidence`；
- [ ] 没有 DOI 的记录 DOI 为空，而不是编造；
- [ ] 报告里写清了未覆盖的子问题与不可解析文件。
