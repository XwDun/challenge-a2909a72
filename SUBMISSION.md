# 源约束文献检索（source-bound-literature-retrieval）｜Skill 作品提交

### 作品介绍

作品名称：源约束文献检索（source-bound-literature-retrieval）

一句话介绍：给 Agent 一个研究问题和一文件夹的检索结果，它只在材料里找文献，每条候选都落到具体文件和 JSON 指针上，逐条引用原文，并说明排除了什么。

所属领域：学术文献检索 / 科研信息检索

作者：XwDun

作品版本：v1.5.0（参评 Attempt 172726，平台独立评测 80.00 / 100；上一版 v1.4.0 为 77.00）

作品链接：<https://github.com/XwDun/challenge-a2909a72>（标签 `v1.5.0` 为参评版本，`attempt-154235` 为上一版 v1.4.0）

## 第一部分｜Must Have（必须提供）

### 一、好任务

#### 1.1 解决什么问题？

现在做文献检索很快：Crossref、OpenAlex、Europe PMC 都能一次返回几十条 JSON。真正花时间的是接下来这一步——从返回里挑出值得读的，合并重复，核对该引的文献是不是真的存在。

课题组里常见的做法是打开 JSON 一条条看标题、年份、期刊，遇到重复的凭作者和标题猜，最后把清单贴进笔记。三个地方最容易出错：

1. **漏看。** 一次检索两个库，翻完第一个文件就以为看完了，另一个库返回的论文再也没人打开。
2. **重复。** 同一篇论文在两个库里各出现一次，标题大小写、作者写法还不一样；手工合并全凭眼力，合并错了比不合并更麻烦。
3. **不可核对。** 清单交出去以后，别人问“这篇为什么在里面”“这个 DOI 对吗”，只能再翻一遍原始响应。

让通用 Agent 直接做这件事也有类似问题：它往往不读文件，凭记忆列一份“相关文献”，标题和 DOI 看起来都合理，对着原始响应一查，有的根本不在这次的检索结果里；也可能只看第一个文件就作答。对科研来说“看起来合理”远远不够，每一条都要能回到原文。

所以我做了这个 Skill：**把检索范围限制在给定语料里，每条候选必须有出处、有原文依据；找不到就如实说找不到。**

#### 1.2 具体任务是什么？

为了验证，我用两个公开接口在 2026-12-20 取回的真实响应搭了一个检索任务。材料、Prompt、运行结果、复核脚本都在仓库里，可以直接重跑。

| 项目 | 内容 |
| --- | --- |
| 任务目标 | 从 100 条真实检索记录里，找出 2019–2024 年发表、与钙钛矿太阳电池界面钝化或长期稳定性直接相关的论文，给出最相关的 10 篇并排序 |
| 输入材料 | `tasks/perovskite-passivation/materials/crossref_items.json`（Crossref，限定 `type:journal-article`，50 条）和 `openalex_page.json`（OpenAlex，50 条） |
| 任务要求 | `tasks/perovskite-passivation/task.md` 的完整 Prompt（见下） |
| 预期结果 | `result.json`（10 条候选，含来源定位与逐条证据）、`report.md`（人读的报告）、`queries.jsonl`、`evidence/` |
| 怎样算好 | 10 条全部在年份范围内且无重复 DOI；每条能回指到 `materials/` 的文件与 JSON 指针；相关性依据引用原文；排除记录与局限写清楚 |

**任务 Prompt（节选）**

> 我在写一篇关于钙钛矿太阳电池界面钝化与长期稳定性的综述，手头有两份刚检索回来的结果……只保留 2019–2024 年发表的论文；主题须与界面钝化或器件长期稳定性直接相关；两份结果里可能有重复记录，合并时保留信息更全的一条；给出最相关的 10 篇，按相关性从高到低排序；每条给出 DOI、作者、年份、期刊，并写明它为什么相关——要引用标题或摘要里的原话；说明你排除了哪些记录、为什么排除，以及这次检索的局限。

这 100 条记录都有真实 DOI，可以逐条在线核对；语料固定，任何人拉下仓库都能复现同一结果。

### 二、好作品

#### 2.1 实际做出了什么？

一个可以直接运行的 Skill：23 个文本文件、241,292 字节（约 236 KB，v1.5.0），只依赖 Python 标准库，不需要联网。

| 路径 | 作用 |
| --- | --- |
| `SKILL.md` | Agent 入口：三条硬性规则、一行命令、输入输出、异常处理 |
| `scripts/run_case.py` | 零参数入口：读 `/input/case.json`，写 `/app/output/result.json` |
| `scripts/litsearch.py` | 命令行：`run` / `ask` / `probe` / `selfcheck` / `baseline` / `demo` / `summary` |
| `scripts/lit_case.py` | 按语义读取案例：研究问题、约束、输出契约、引文图、自带 queries |
| `scripts/lit_ingest.py` | 文件发现与格式解析：JSON/JSONL、CSV/TSV、BibTeX、RIS、XML/JATS、HTML、PDF |
| `scripts/lit_dedup.py` | 跨源合并：DOI 精确匹配 + 受保护的标题/年份/作者匹配 |
| `scripts/lit_rank.py` | 术语扩展、BM25F、facet 覆盖、伪相关反馈、引文图扩展、逐条证据 |
| `scripts/lit_contract.py` | 结果组装、契约字段映射、自检 |
| `scripts/lit_report.py` | `report.md`、查询日志、筛选表、语料索引 |
| `scripts/lit_live.py` | 可选在线兜底（Crossref / Europe PMC / OpenAlex） |
| `assets/glossary.json` | 155 组中英术语/缩写对照 |
| `references/`、`examples/` | 方法、接口、运维、评测说明；合成示例（DOI 前缀 10.5555） |

**怎么用。** 安装就是把整个目录复制到 harness 的 skills 目录（例如 `~/.claude/skills/source-bound-literature-retrieval/`，评测环境为 `/skills/weekly-skill/`），不需要装任何依赖。之后有两种用法：

```bash
# 1) 有 case.json 的环境（评测、批处理）
python3 "$SKILL_DIR/scripts/run_case.py"

# 2) 日常：一个问题和一文件夹材料，不需要写 case.json
python3 "$SKILL_DIR/scripts/litsearch.py" ask \
  --question "钙钛矿太阳电池界面钝化与稳定性，2019–2024 年有哪些关键论文？" \
  --roots ./materials --out ./out --top-k 10
```

环境要求：Python 3；PDF 文本提取可选 `pdftotext` / `pypdf` 等工具，都没有时会明确报 `pdf_text_unavailable` 而不是静默跳过；不需要网络。

**这次实际跑的过程。** 在仓库根目录依次执行：

```text
$ python3 scripts/litsearch.py probe --case tasks/perovskite-passivation/case.json
{
  "case_id": "perovskite-passivation-2019-2024",
  "question": "我在写一篇关于钙钛矿太阳电池界面钝化与长期稳定性的综述，……",
  "constraints": {"year_from": 2019, "year_to": 2024, "top_k": 10},
  "contract_pointer": "/output_contract",
  "contract_fields": [ ... 7 个字段 ... ]
}

$ python3 scripts/litsearch.py run --case tasks/perovskite-passivation/case.json \
      --out runs/perovskite-passivation/skill --live off
case=perovskite-passivation-2019-2024 status=completed candidates=10
terms=11/15 expansions=6 facets=3 rounds=3
 1. 2022 | Enhanced Thermal Stability of Planar Perovskite Solar Cells Through Triphenylphosphine Interfac… | 10.1002/cssc.202102189 | 93.5
 2. 2019 | ITIC-based bulk heterojunction perovskite film boosting the power conversion efficiency and sta… | 10.1016/j.solener.2018.12.014 | 92.6
 3. 2024 | Synergistic Passivation of Bulk and Interfacial Defects Improves Efficiency and Stability of In… | 10.1002/solr.202400658 | 89.1
 ...
outputs: result.json | report.md | queries.jsonl | evidence/

$ python3 tools/verify_artifacts.py tasks/perovskite-passivation \
      runs/perovskite-passivation/skill/result.json
 1 OK  openalex_page.json  /results/23  Enhanced Thermal Stability of Planar Perovskite Solar Cells
 ...
resolved 10/10
```

`run` 写出的文件（v1.5.0 实测）：

| 文件 | 大小 | 内容 |
| --- | --- | --- |
| `result.json` | 153,887 B | 主结果：10 条候选、查询计划、覆盖、去重、不确定性、契约映射 |
| `report.md` | 11,147 B | 人读的报告：查询计划表、候选表、逐条追溯 |
| `queries.jsonl` | 2,763 B | 每轮查询的扩展词与命中数 |
| `evidence/records.jsonl` | 118,579 B | 88 条去重后记录的完整字段与证据 |
| `evidence/screening.csv` | 11,694 B | 每条记录的纳入/排除与理由 |
| `evidence/corpus_index.json` | 30,814 B | 语料索引（rid、标题、来源、指针） |
| `run_manifest.json` | 1,504 B | 输入哈希、耗时（0.2 秒）、计数 |

（`result.json` 与 `run_manifest.json` 里的 `version` 字段是结果 schema 的版本 1.0.0；Skill 包的版本见 `CHANGELOG.md`，当前为 1.5.0。）

**结果长什么样。** `report.md` 里的候选表（前 3 行）：

| # | year | first author | title | venue | DOI | score |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | 2022 | Mariyappan Thambidurai | Enhanced Thermal Stability of Planar Perovskite Solar Cells Through Triphenylphosphine Interface Passivation | ChemSusChem | 10.1002/cssc.202102189 | 93.5 |
| 2 | 2019 | Ranbir Singh | ITIC-based bulk heterojunction perovskite film boosting the power conversion efficiency and stability of the … | Solar Energy | 10.1016/j.solener.2018.12.014 | 92.6 |
| 3 | 2024 | Saikiran S. Khamgaonkar | Synergistic Passivation of Bulk and Interfacial Defects Improves Efficiency and Stability of Inverted Perovsk… | Solar RRL | 10.1002/solr.202400658 | 89.1 |

`result.json` 里第 1 条的来源与证据（节选）：

```json
{
  "rank": 1,
  "title": "Enhanced Thermal Stability of Planar Perovskite Solar Cells Through Triphenylphosphine Interface Passivation",
  "year": 2022, "venue": "ChemSusChem", "doi": "10.1002/cssc.202102189",
  "source_locator": {
    "file": "materials\\openalex_page.json",
    "pointer": "/results/23",
    "native_id": "https://openalex.org/W4220946023"
  },
  "relevance_evidence": {
    "matched_terms": ["device", "interface", "stability", "perovskite", "passivated", "passivation", "passivator"],
    "matched_in_fields": {"passivation": ["title", "abstract"], "stability": ["title", "abstract"]},
    "facets_covered": ["钙钛矿太阳电池界面钝化", "长期稳定性", "界面钝化或器件长期稳定性"],
    "quote": "Enhanced Thermal Stability of Planar Perovskite Solar Cells Through Triphenylphosphine Interface Passivation"
  }
}
```

打开 `materials/openalex_page.json`，按 `/results/23` 取到的就是这条记录；`verify_artifacts.py` 对 10 条逐一做了这个动作，返回 `resolved 10/10`。

**Agent 最后会给用户这样一段话**（数字取自本次运行）：

> 从 100 条记录里筛出 2019–2024 年范围内的 61 条（合并了 12 条跨库重复，排除了 26 条年份不符和 1 条期号封面），最相关的 10 篇如下：
>
> 1. Enhanced Thermal Stability of Planar Perovskite Solar Cells Through Triphenylphosphine Interface Passivation — ChemSusChem, 2022, 10.1002/cssc.202102189
> 2. ITIC-based bulk heterojunction perovskite film boosting the power conversion efficiency and stability of the perovskite solar cell — Solar Energy, 2019, 10.1016/j.solener.2018.12.014
> 3. Synergistic Passivation of Bulk and Interfacial Defects Improves Efficiency and Stability of Inverted Perovskite Solar Cells — Solar RRL, 2024, 10.1002/solr.202400658
> ……
>
> 每条的依据都在 `report.md` 里：命中了哪些词、在标题还是摘要、引用的原话，以及它在 `materials/` 中的位置（例如第 1 条在 `openalex_page.json` 的 `/results/23`）。这次只在给定的 100 条记录里检索，语料之外的文献没有覆盖。

![图 1：这个任务从输入到产物经过的步骤](figures/fig1_pipeline.png)

#### 2.2 有什么好方法？

**（1）每条候选都带指回原文件的指针。** `source_locator` 记录文件、JSON 指针和合并前的所有来源；`relevance_evidence` 记录命中了哪些词、命在标题还是摘要、覆盖了哪个子问题，以及一段逐字引用。评审不运行程序，按指针打开文件就能核对。本次 10 条全部通过独立脚本回查。

**（2）中文问题、英文语料，中间是一张术语表。** 语料是英文的，问题往往用中文提出。直接按字面匹配，100 条里 0 条命中；Skill 通过 155 组中英术语把问题扩展成 15 个基础词（11 个在语料中出现，6 组扩展），再用这些词去检索。这一步决定了中文提问能不能用。

**（3）跨源去重宁保守不冒进。** DOI 相同直接合并；没有 DOI 时，要求标题相似度 ≥ 0.97、年份一致、且共享作者；DOI 或期刊对不上时阈值提高到 0.99，另加数字守卫（`Part 1` 与 `Part 2` 这类只有数字不同的标题不合并）。本次 100 条读入、合并 12 条、剩 88 条；实测前 10 条里没有重复 DOI。

**（4）排序有依据，也能解释。** BM25F 按标题、关键词、摘要、期刊、作者、全文分字段加权，叠加 facet 覆盖与术语覆盖率，再做一轮伪相关反馈（Rocchio）和轻度 MMR。`result.json` 里每条都写了自己胜在哪一轮、命中哪些词，分数可以逐项复算。

**（5）排除也要留痕。** 年份超出范围 26 条、期号封面 1 条，都逐条写进 `screening`（含原因）；子问题覆盖情况写进 `coverage`；语料边界、缺失元数据、PDF 解析失败写进 `uncertainty`。

**（6）失败路径和成功路径一样有输出。** 空语料输出 `status=empty` 并说明；词汇几乎不重叠时降级排序并标 `degraded`；未捕获异常会落一份 `status=partial`、带 `case_id` 与 traceback 的结构化 `result.json`，不会崩溃后什么都不剩。

**（7）确定性。** 相同输入重复运行，`result.json` 字节一致（本次两次运行 SHA-256 相同），结果里没有时间戳，同分按年份与标题稳定排序。

### 三、好效果

#### 3.1 效果怎么样？

**（一）同一个真实任务的对照：裸检索与加载 Skill。**

`tools/baseline_naive.py` 做的是“不加载 Skill 时的直接做法”：读两个 JSON，按年份过滤，用英文关键词（`perovskite` 且 `passivation` 或 `stability`）筛，按接口返回顺序取前 10；不扩词、不合并、不留证据。它不是 LLM 基础 Agent，但用的是同一份材料、同一个问题和同一组约束。

| 对比项目 | 裸检索 | 加载 Skill（v1.5.0） |
| --- | --- | --- |
| 中文原句 | 字面匹配，0 条命中 | 经术语表扩展成 15 个基础词，11 个在语料中出现 |
| 候选池 | 69 条（其中 29 条没有摘要） | 100 条读入，合并 12 条重复得 88 条，再按年份与期号封面排除 27 条，余 61 条 |
| 前 10 条来源 | Crossref 10 条、OpenAlex 0 条 | Crossref 4 条、OpenAlex 6 条 |
| 重复 | 未检查（候选池 69 条里有 6 条重复 DOI；前 10 恰好无重复） | 合并 12 条并记录原因 |
| 排除记录 | 无记录 | 27 条，逐条写原因 |
| 带文件 + JSON 指针 | 0/10 | 10/10 |
| 带逐字引用 | 0/10 | 10/10 |
| 与另一份前 10 的重合 | 与 Skill 前 10 只重合 2 条 | — |
| 独立脚本回查 | — | 10/10 一致 |
| 运行时间（含 Python 启动） | 0.45 秒 | 0.8 秒（脚本内部 0.2 秒） |

![图 2：同一个任务，裸检索与加载 Skill 的结果对比](figures/fig2_effect.png)

差别最大的是“来源”和“可核验”：裸检索只看完了 Crossref 的 50 条就凑满了 10 条，OpenAlex 的 50 条从头到尾没被用上；Skill 先把两个库合并去重，再在 61 条里排序，前 10 来自两个库，且每条都能回查。

**（二）真实产物。**

- 10 条候选的完整清单：`runs/perovskite-passivation/skill/report.md`，每条带年份、第一作者、标题、期刊、DOI、分数和命中词；
- 主结果：`runs/perovskite-passivation/skill/result.json`；
- 逐条回查输出：`tools/verify_artifacts.py` 返回 `resolved 10/10`；
- 对照结果：`runs/perovskite-passivation/baseline/naive_top10.json`；
- 原始响应：`tasks/perovskite-passivation/materials/`（100 条，真实 DOI，可在线核对）。

**（三）平台独立评测。**

平台在 3 个固定的源约束案例上、每个案例 3 次重复，用官方 DeepSeek Harness 分别运行基础 Agent 与加载 Skill 的 Agent，由外部 Harbor 评测器打分。参评版本 v1.5.0（Attempt 172726）得 **80.00 / 100**（`harbor_reward 0.8`、`gradable=true`、`state=final`）；上一版 v1.4.0（Attempt 154235）为 77.00。查分时该题公开的前 100 条已评分提交区间为 70.33–80，中位数 73.67，上四分位 76。

| 对比项目 | 加载 Skill | 基础 Agent 裸跑 |
| --- | --- | --- |
| 模型及档位 | 平台官方 DeepSeek Harness（档位由平台记录，参赛者端显示为 `unknown`） | 平台同一轮对照运行，配置由平台控制 |
| 任务完成情况 | 3 个固定案例 × 3 次重复，均产出 `result.json`；v1.5.0 评测完整结束 | 未获取（平台白板不公开） |
| 实际效果 | v1.5.0 平台独立评测 **80.00 / 100**（Attempt 172726） | 未获取（白板不公开） |
| 原始产物或链接 | 仓库标签 `v1.5.0`；`evaluation/` 含 `attempts.md`、回归测试原始输出、示例结果 | — |
| 耗时、Token 消耗 | 脚本侧 0.2 秒 / 案例；模型侧 Token 平台未回传 | 未获取 |

相对 v1.4.0，v1.5.0 的改动是四类过滤/清洗（期号封面、分句、来源词、重跑自我摄取，见第五节 4–7）、一个跨进程确定性修复（第五节 8）和一个 `ask` 入口，命令行接口与 `result.json` 的 schema 未变；平台得分从 77.00 变为 80.00。该题历次提交与得分为：152774（v1.0.0）64.33、153774（v1.1.0）72.67、153848（v1.1.0 + PDF 回退）64.67、153932（v1.2.0）63.67、153990（v1.3.0）72.33、154235（v1.4.0）77.00、172726（v1.5.0）80.00。其中 153932 与 153990 的功能代码只差一个 `GITHUB_URL.txt`，得分相差 8.66，说明平台得分存在明显的运行期波动，单次分数不宜当作能力刻度。

#### 3.2 亮点是什么？

**第一，结果可回查，这是最实在的改进。** 10 条候选全部带文件 + JSON 指针 + 逐字引用，独立脚本按指针打开原文件回查，10/10 一致。对科研场景来说，“能核对”比“看起来合理”重要。

**第二，一句话就能用。** `ask` 子命令只需要一个中文问题和一文件夹材料，不用写 `case.json`；问题里的年份、top-k 会被解析成约束。回到本次任务：中文原句直接匹配是 0 条，术语表扩展之后才有的查。

**第三，把“排除了什么、缺什么”写进结果。** 27 条被排除的记录逐条有原因，3 个子问题逐一标注覆盖情况，语料之外的文献不会假装检索过。一个会给答案、也会说边界的工具，才适合放进科研流程。

**第四，是在真实材料上改出来的。** 用这 100 条真实记录一跑，暴露了五个以前测试没发现的问题：一条期号封面排进了前 10；分句把“请从 Crossref 与 OpenAlex 检索结果中……”当成了子问题；“crossref / openalex / 2019 / 10”混进了查询词；重跑时把上一次的 `result.json` 当成了语料；同样输入两次运行，facet 扩展词的顺序会随进程变化。这些问题都在 v1.5.0 修掉并写进了回归测试。第五节的记录比任何设计说明都更能说明这个方法是怎么变好的。

#### 3.3 遗憾是什么？

1. **没有 LLM 基础 Agent 的对照数字。** 本地没有官方 Harness，平台白板也不公开。3.1 的“裸检索”是检索基线，不是基础 Agent——后者可能会自己写代码读 JSON，效果会好于裸检索，也可能更差（比如编造 DOI），这需要玻尔补测。
2. **只有一个真实任务。** 100 条记录、一个领域；还没有在多个领域、上千条记录、含 PDF 的语料上系统测试。
3. **平台分数波动大。** 七次有效分数落在 63.67–80.00，两版同代码差 8.66 分；80.00 是其中最高的一次，不能说明 v1.5.0 稳定在 80 分。
4. **PDF 只处理文本层。** 扫描件、双栏表格、跨页公式没有接 OCR，抽不出文字时只能如实报告 `pdf_text_unavailable`。
5. **术语表覆盖有限。** 155 组中英对照；超出范围的同义词、缩写或小语种写法，召回会退回词面匹配与伪相关反馈。
6. **去重偏保守。** 宁可不合并，可能给用户留下重复条目；中英文标题互译这类跨语言重复也合并不了。
7. **没有真实用户反馈。** 目前的证据来自平台自动评测、作者本人的回归测试和这一个真实任务，还没有在课题组里长期使用。
8. **依赖 Python 3。** 没有 Python 的环境（例如只给浏览器或纯对话的 Agent）用不了。

如果继续做，最优先的三件事：补一轮基础 Agent 对照；在 3–5 个不同领域的真实检索上复测并统计错排；把 PDF 的版面恢复与 OCR 接进来。

## 第二部分｜Nice to Have（鼓励提供）

### 四、行业研究与见贤思齐

我没有做过系统性的行业测评，下面只说设计时参照了什么、以及和常见做法的区别。

| 参照对象 | 借了什么 | 在本作品里怎么用 |
| --- | --- | --- |
| BM25 / BM25F（Robertson & Zaragoza） | 分字段加权的词面相关性 | 标题、关键词、摘要、期刊、作者、全文分别加权 |
| Rocchio 伪相关反馈 | 用首轮高分结果扩展查询 | 第三轮检索的查询词由前两轮的高分记录反推 |
| MMR（Carbonell & Goldstein） | 结果多样性 | 对同主题高度相似的候选做轻度惩罚 |
| Crossref / OpenAlex / Europe PMC 的公开响应格式 | 记录字段与嵌套结构 | 语料解析与跨源合并的字段来源 |
| 系统综述筛选工具（Rayyan、ASReview）的筛选记录 | 保留纳入/排除理由 | 每条被过滤的记录在 `screening` 里留原因 |
| 通用检索产品（Elicit、Consensus）的交互 | 问题驱动 | 只作定位参照；本作品不做问答，只做可核验的候选集 |

一个直接的判断：通用检索产品回答“可能相关的文献有哪些”，科研里还有一半工作量在核对——核对元数据、核对来源、核对为什么这条被排除。本作品把重点放在这一半，因此选了“源约束 + 逐条证据”的路线，而不是让大模型自由发挥。以上产品我没有实际评测，只作为设计参照。

### 五、开发心得与失败尝试

**（1）平台规则和程序逻辑一样，要先读清楚。** 第一次提交（152770）被预检拒绝，原因是示例材料里有一个 `.jsonl` 文件，而平台不支持这种 Skill 资源类型；第二次（153757）是因为同一份 Skill 同时放在 `outputs/` 和 `outputs/submission/`，评测器发现两个内容不一致的 Skill 根。两次都没进入评测，也没扣次数。后来提交前都先跑 `--dry-run`。

**（2）去重阈值不能拍脑袋。** 最早的版本阈值偏松，1500 条模板化标题（`… study number 1015: methods and applications` 这类）被合并掉 1480 条。加入数字守卫、年份/作者/DOI 条件和 0.97/0.99 两档阈值后，同一测试的误合并降到 0。这件事让我放弃了一个直觉：相似度高不等于同一篇。

**（3）真实 API 的字段位置和文档不一样。** Europe PMC 的期刊名在 `journalInfo.journal.title`，OpenAlex 在 `primary_location.source.display_name`，第一版直接取顶层字段，期刊列全是空的。加了两级嵌套回退后才补齐。

**（4）期号封面会混进前 10。** 真实任务里，一条标题为“……Which One is More Effective? (Adv. Mater. Interfaces 9/2021)”的期号封面被排到了第 8 位——Crossref 把它标成 `journal-article`，没有摘要，标题和真论文几乎一样。v1.5.0 加了规则：标题带期号括号且无摘要的记录按“期号封面/勘误”排除，并在 `screening` 里写原因。

**（5）分句不能把“要求”当“问题”。** 第一版把“请从随附的 Crossref 与 OpenAlex 检索结果中，找出 2019–2024 年发表……”切成了一个子问题，覆盖率为 0，`uncertainty` 里多出一条本不存在的缺口。现在会先去掉指代请求本身的词（库名、年份、“给出最相关的 10 篇”“按相关性排序”等），再判断剩下的短语有没有实质内容。子问题从 4 个降到 3 个，覆盖率 100%。

**（6）题面里的库名和数字会污染查询词。** `crossref`、`openalex`、`2019`、`10` 都进过基础词表，让来自某个库的记录凭空多一点分。现在来源名、文件名和纯数字不再进入查询词。

**（7）重跑会把自己的输出当成语料。** 输出目录在案例目录里时，第二次运行会把上一次的 `result.json` 里的 10 条候选当成新记录读进来（100 条变 110 条）。现在带 litsearch `run_manifest.json` 的目录会被识别为输出目录并排除。

**（8）跨进程的不确定性来自 set 的遍历顺序。** 同一份输入两次运行，`result.json` 里 facet 的扩展词顺序不同（Python 的字符串哈希每个进程不同）。排序前对扩展词排序后，两次运行的 SHA-256 一致。这个问题在之前的回归测试里没暴露，是真实任务上对比两次运行才发现的。

**（9）命令行工具的版本也要跟上。** 平台提示 CLI 0.1.59 已过期；官方安装脚本给出的 0.1.61 包实际以未压缩 tar 形式下发，和脚本里公布的 SHA-256 对不上。检查包内 `version` 与目录结构完整后，从官方地址安装。教训是：校验失败时先弄清楚是格式差异还是内容被改。

### 六、真实用户反馈

暂无。目前的证据来自平台自动评测、作者本人的回归测试和这一个真实检索任务。

## 附录

**A. 附件与链接**

- Skill 压缩包：`source-bound-literature-retrieval-v1.5.0.zip`（23 个文件，解压后 241,292 字节，压缩包 84,914 字节，含 `SKILL.md`、`scripts/`、`assets/`、`references/`、`examples/`）
- GitHub 仓库：<https://github.com/XwDun/challenge-a2909a72>
  - 参评版本：<https://github.com/XwDun/challenge-a2909a72/tree/v1.5.0>
  - 上一版：<https://github.com/XwDun/challenge-a2909a72/tree/attempt-154235>
- 真实任务：`tasks/perovskite-passivation/`（`task.md`、`case.json`、`materials/`）
- 运行记录：`runs/perovskite-passivation/`（`skill/` 与 `baseline/`）
- 复核与对照脚本：`tools/verify_artifacts.py`、`tools/baseline_naive.py`、`tools/fetch_snapshot.mjs`
- 图：`figures/fig1_pipeline.png`、`figures/fig2_effect.png`
- 声明：作品为作者原创，只使用 Python 标准库与公开数据格式；示例数据全部为合成（DOI 前缀 `10.5555`）；真实任务的 100 条记录来自 Crossref 与 OpenAlex 的公开接口，不含任何账号凭据或 API Key；平台评测数据取自 `play.bohrium.com` 的接口记录。

**B. 复现命令**

```bash
# 0) 取回同样的两份响应（已随仓库提供，如需重取）
node tools/fetch_snapshot.mjs tasks/perovskite-passivation/materials

# 1) 跑真实任务
python3 scripts/litsearch.py run --case tasks/perovskite-passivation/case.json \
        --out runs/perovskite-passivation/skill --live off

# 2) 不看 case.json，直接问
python3 scripts/litsearch.py ask \
        --question "钙钛矿太阳电池界面钝化与稳定性，2019–2024 年有哪些关键论文？" \
        --roots tasks/perovskite-passivation/materials --out runs/ask-demo --top-k 10

# 3) 裸检索对照
python3 tools/baseline_naive.py tasks/perovskite-passivation/materials \
        runs/perovskite-passivation/baseline

# 4) 逐条回查指针
python3 tools/verify_artifacts.py tasks/perovskite-passivation \
        runs/perovskite-passivation/skill/result.json

# 5) 核对输出契约
python3 scripts/litsearch.py selfcheck --case tasks/perovskite-passivation/case.json \
        --result runs/perovskite-passivation/skill/result.json
```

**C. 已知边界**

- 只检索给定语料；语料里没有的文献不会出现在结果里（这正是“源约束”的意思），语料之外的覆盖情况在 `uncertainty` 里声明。
- 无文本层的 PDF 不解析，记入 `run.corpus_stats.errors`。
- 单次运行最多扫描 4000 个文件、单个文件 40 MB。
- 在线检索默认 `auto`：只在语料少于 5 条时联网，可用 `--live off` 关闭。
- 依赖 Python 3；没有 Python 运行环境时无法使用。

**D. 提交记录**

| Attempt | 版本 | 结果 |
| --- | --- | --- |
| 152770 | v1.0.0 | 预检拒绝（`.jsonl` 资源类型），未评分 |
| 152774 | v1.0.0 | 64.33 |
| 153757 | v1.1.0 | 预检拒绝（多个 Skill 根），未评分 |
| 153774 | v1.1.0 | 72.67 |
| 153848 | v1.1.0 + PDF 回退 | 64.67 |
| 153932 | v1.2.0 | 63.67 |
| 153990 | v1.3.0 | 72.33 |
| 154235 | v1.4.0 | 77.00 |
| **172726** | **v1.5.0** | **80.00** |
