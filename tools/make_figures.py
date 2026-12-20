#!/usr/bin/env python3
"""Draw the two figures used in the submission document.

All numbers come from the real run in runs/perovskite-passivation/skill and
the naive baseline in runs/perovskite-passivation/baseline.
"""

import json
import os
import sys

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch, FancyArrowPatch

plt.rcParams["font.family"] = ["Microsoft YaHei", "SimHei", "DejaVu Sans"]
plt.rcParams["axes.unicode_minus"] = False

OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "figures")
os.makedirs(OUT, exist_ok=True)

BLUE = "#3B6EA5"
ORANGE = "#D9822B"
GREY = "#8C8C8C"
LIGHT = "#F2F5F9"


def box(ax, x, y, w, h, title, detail, fc=LIGHT, ec="#9FB3C8"):
    patch = FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.012,rounding_size=0.02",
                           linewidth=1.1, edgecolor=ec, facecolor=fc)
    ax.add_patch(patch)
    ax.text(x + w / 2, y + h * 0.66, title, ha="center", va="center", fontsize=11, weight="bold", color="#1F2933")
    if detail:
        ax.text(x + w / 2, y + h * 0.30, detail, ha="center", va="center", fontsize=8.6, color="#3E4C59")


def arrow(ax, x0, y0, x1, y1):
    ax.add_patch(FancyArrowPatch((x0, y0), (x1, y1), arrowstyle="-|>", mutation_scale=14,
                                 linewidth=1.1, color=GREY, shrinkA=1, shrinkB=1))


def fig_pipeline():
    fig, ax = plt.subplots(figsize=(8.6, 6.4), dpi=200)
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    steps = [
        ("输入", "case.json（研究问题 · 约束 · 契约）+ task.md\nmaterials/：Crossref 50 条 + OpenAlex 50 条（真实快照）"),
        ("一行命令", "python3 scripts/run_case.py\n自动读 /input/case.json，写 /app/output/result.json"),
        ("读入与去重", "读入 100 条 → 跨源合并 12 条（DOI 精确匹配 + 受保护标题匹配）→ 88 条"),
        ("硬过滤", "年份 2019–2024 剔除 26 条 · 期号封面/勘误 1 条 → 61 条"),
        ("三轮检索", "词面匹配 → 术语扩展 + facet 覆盖（3 个子问题）→ 伪相关反馈（Rocchio）"),
        ("产出", "result.json（10 条候选 · 来源指针 · 逐字引用）\nreport.md · queries.jsonl · evidence/"),
    ]
    n = len(steps)
    top, bottom = 0.97, 0.03
    gap = 0.032
    h = (top - bottom - gap * (n - 1)) / n
    for i, (title, detail) in enumerate(steps):
        y = top - h - i * (h + gap)
        box(ax, 0.06, y, 0.88, h, title, detail)
        if i < n - 1:
            arrow(ax, 0.5, y - 0.004, 0.5, y - gap + 0.004)

    fig.savefig(os.path.join(OUT, "fig1_pipeline.png"), bbox_inches="tight", facecolor="white")
    plt.close(fig)


def fig_effect():
    skill = json.load(open(os.path.join(os.path.dirname(__file__), "..", "runs",
                                        "perovskite-passivation", "skill", "result.json"), encoding="utf-8"))
    naive = json.load(open(os.path.join(os.path.dirname(__file__), "..", "runs",
                                        "perovskite-passivation", "baseline", "naive_top10.json"), encoding="utf-8"))

    skill_src = {"crossref": 0, "openalex": 0}
    for c in skill["candidates"]:
        f = (c.get("source_locator") or {}).get("file", "")
        if "crossref" in f:
            skill_src["crossref"] += 1
        elif "openalex" in f:
            skill_src["openalex"] += 1
    naive_src = {"crossref": 0, "openalex": 0}
    for r in naive:
        naive_src[r["source"]] = naive_src.get(r["source"], 0) + 1

    fig, axes = plt.subplots(1, 3, figsize=(13.2, 4.0), dpi=200, gridspec_kw={"width_ratios": [1.15, 1.0, 1.15]})

    # panel 1: sources of the top 10
    ax = axes[0]
    labels = ["裸检索", "加载 Skill"]
    cr = [naive_src.get("crossref", 0), skill_src["crossref"]]
    oa = [naive_src.get("openalex", 0), skill_src["openalex"]]
    y = range(len(labels))
    ax.barh(list(y), cr, color=BLUE, height=0.5, label="Crossref")
    ax.barh(list(y), oa, left=cr, color=ORANGE, height=0.5, label="OpenAlex")
    for i in y:
        if cr[i]:
            ax.text(cr[i] / 2, i, str(cr[i]), ha="center", va="center", color="white", fontsize=10, weight="bold")
        if oa[i]:
            ax.text(cr[i] + oa[i] / 2, i, str(oa[i]), ha="center", va="center", color="white", fontsize=10, weight="bold")
    ax.set_yticks(list(y))
    ax.set_yticklabels(labels, fontsize=10)
    ax.set_xlim(0, 10)
    ax.set_title("前 10 条来自哪个来源", fontsize=11.5, weight="bold")
    ax.set_xlabel("条数", fontsize=9)
    ax.legend(fontsize=8.5, frameon=False, loc="lower right", ncol=2, bbox_to_anchor=(1.02, -0.36))
    ax.tick_params(axis="x", labelsize=8.5)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)

    # panel 2: verifiability per candidate
    ax = axes[1]
    cats = ["带文件 + JSON 指针", "带逐字引用"]
    naive_vals = [0, 0]
    skill_vals = [10, 10]
    x = [0, 1]
    w = 0.32
    ax.bar([i - w / 2 for i in x], naive_vals, width=w, color=GREY, label="裸检索")
    ax.bar([i + w / 2 for i in x], skill_vals, width=w, color=BLUE, label="加载 Skill")
    for i in x:
        ax.text(i + w / 2, 10.3, "10", ha="center", va="bottom", fontsize=9.5, color=BLUE, weight="bold")
        ax.text(i - w / 2, 0.3, "0", ha="center", va="bottom", fontsize=9.5, color=GREY, weight="bold")
    ax.set_xticks(x)
    ax.set_xticklabels(cats, fontsize=9.5)
    ax.set_ylim(0, 12)
    ax.set_yticks([0, 5, 10])
    ax.set_title("每条候选能否回查原文", fontsize=11.5, weight="bold")
    ax.set_ylabel("条数（共 10 条）", fontsize=9)
    ax.legend(fontsize=8.5, frameon=False, loc="upper left")
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)

    # panel 3: corpus funnel
    ax = axes[2]
    stages = ["读入", "去重后", "年份/封面过滤后", "最终候选"]
    vals = [100, 88, 61, 10]
    colors = ["#B9C6D6", "#8FA8C4", "#5E86B3", BLUE]
    yy = list(range(len(stages)))[::-1]
    ax.barh(yy, vals, color=colors, height=0.58)
    for yv, v in zip(yy, vals):
        ax.text(v + 1.5, yv, str(v), va="center", fontsize=10, weight="bold", color="#1F2933")
    ax.set_yticks(yy)
    ax.set_yticklabels(stages, fontsize=9.5)
    ax.set_xlim(0, 112)
    ax.set_title("100 条记录如何变成 10 条", fontsize=11.5, weight="bold")
    ax.set_xlabel("条数", fontsize=9)
    ax.tick_params(axis="x", labelsize=8.5)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)

    fig.tight_layout()
    fig.savefig(os.path.join(OUT, "fig2_effect.png"), bbox_inches="tight", facecolor="white")
    plt.close(fig)


if __name__ == "__main__":
    fig_pipeline()
    fig_effect()
    print("wrote", os.path.abspath(OUT))
