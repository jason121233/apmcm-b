# APMCM B 题求解技能（apmcm-b）

亚太杯 **B 题专用**求解技能，覆盖两条线：

- **工程器物线（B1–B3）**：机理建模、外形/膜系/尺寸参数优化、多物理场耦合、布局与运行策略、方案比选与工程可行性。
- **数据统计线（B4）**：附件数据的清洗与防泄漏、相关性挖掘、回归、时序预测（灰色/ARIMA/树/LSTM）、风险评估与聚类分类。

给 DSH（DeepSeek Harness）用；与通用技能 `ultramath` 互补——`ultramath` 管全竞赛通用流程，本技能管 B 题专属判型、参数来源、降级建模、多目标决策，以及数据题的切分、回测与指标口径。A 题（图像/几何）见 `apmcm-a`。

> 事实提醒：历年 APMCM **英文赛** B 题约七成是工程/物理器件题（热辐射器、高铁气动、温室、空调外形、辐射制冷膜），数据题只在部分年份与中文赛出现（如 2024 中文赛 B 洪水预测）。所以本技能两条线都备，**先看附件再判型**，不要默认 B 题就是数据题。

## 安装

```powershell
# Windows
Copy-Item -Recurse -Force .\apmcm-b "$env:USERPROFILE\.dsh\skills\apmcm-b"
```

安装后在 DSH 会话里应能看到 `apmcm-b` 技能；触发词：APMCM / 亚太杯 / B 题 / 外形优化 / 多物理场 / 传热 / 气动 / 膜系 / 时序预测 / 相关性分析 / 风险评估 / 聚类分类。

## 目录

```
apmcm-b/
├── SKILL.md               # 入口：B1–B4 判型（B4 再分 3 子型）、必做清单、五阶段门禁、四条硬口径、降级策略
├── 模型库/                # B01–B20，按需读 1–3 篇（B01–B14 工程线 / B15–B20 数据线）
├── templates/
│   ├── 求解/              # 框架设计、推导、符号表、参数来源、数据核检、冻结数字、降级声明、验证/优化过程表
│   │   └── 问题X_时序求解.py  # B4 纯标准库骨架：扩展窗回测 + 4 基线 + 指标表，改 3 行配置即跑
│   ├── 审稿/              # 三席盲评评分卡（六维，含工程可行性维）
│   └── 论文/              # 中文赛 / 英文赛 LaTeX 模板 + 编译说明
├── scripts/
│   ├── verify_b.py        # 确定性门禁（11 项检查，退出码 0/1/2/3）
│   └── pareto_tools.py    # Pareto 前沿、超体积、归一化加权、支配关系
└── values/thresholds.json # 阈值唯一来源（含 data 节）
```

## 快速开始

```powershell
# 1. 复制模板到赛题目录
Copy-Item -Recurse templates\求解, templates\论文, templates\审稿 <项目目录>\

# 2. 判型后先过 Phase 0 门禁
python "$env:USERPROFILE\.dsh\skills\apmcm-b\scripts\verify_b.py" --root <项目目录> --phase frame

# 3. 编码与优化完成后
python "$env:USERPROFILE\.dsh\skills\apmcm-b\scripts\verify_b.py" --root <项目目录> --phase solve

# 4. 论文写完（最严格）
python "$env:USERPROFILE\.dsh\skills\apmcm-b\scripts\verify_b.py" --root <项目目录> --phase paper
```

数据题（B4）额外两步：先填 `求解/数据核检.md`（六项），再按 `templates/求解/验证/回测.csv`、`模型对比.csv` 出表；门禁会自动切到 data 分支：

```powershell
python "$env:USERPROFILE\.dsh\skills\apmcm-b\scripts\verify_b.py" --root <项目目录> --phase solve
python "$env:USERPROFILE\.dsh\skills\apmcm-b\scripts\verify_b.py" --root <项目目录> --phase paper --json
```

## 门禁查什么

| 检查 | 内容 | 阻断 |
|---|---|---|
| artifacts | 各阶段必备产物是否齐全 | 是 |
| placeholders | `\ph{}`、TODO、模板示例数字残留 | 是 |
| numbers | 论文数字与 `求解/冻结数字.json` 一致 | 是（缺失）/ 接近不等给 WARN |
| figures | PNG 有效 DPI ≥300 或宽度 ≥900 px | 是 |
| latex | `论文.log` 中 `!` 错误行 = 0、交叉引用无 undefined | 是 |
| units | 符号表 ≥8 行且含单位/量纲列 | 是 |
| params | 参数来源表 ≥10 行、来源类型合法、"假设"占比 ≤30%（B4 自动跳过） | 是 |
| engineering | 降级声明四字段、守恒残差 ≤2%、初值 ≥3 与算法 ≥2、Pareto ≥5 点（B4 自动跳过） | 是（按题型） |
| data | 数据核检六项、回测 ≥3 折、模型 ≥3（含基线）、指标列 ≥2、区间表 | 是（仅 B4） |
| perf | 至少一张"方案/方法对比"结果表（≥2 行） | 是 |
| review | 三席权重和 = 1、单席 <70 不通过 | 是（review 阶段） |

退出码：`0` 全过 / `1` 阻断 / `2` 参数或目录错误 / `3` 缺依赖（结果未验证，**不算通过**）。

## Pareto 工具

```powershell
python scripts\pareto_tools.py --csv 求解\优化\Pareto.csv --objectives cost:min,eff:max --weights 0.4,0.6 --out 求解\优化\精选.csv
python scripts\pareto_tools.py --csv 求解\优化\Pareto.csv --objectives cost:min,eff:max --check baseline=原始设计,ours=优化方案
```

## 环境

- Python ≥3.10；`numpy` 必需；`Pillow` 用于图 DPI 校验；`scipy` 可选（优化示例、Wilcoxon、GEV/GPD）。
- 数据线可选：`pandas`、`statsmodels`（ARIMA/ADF）、`scikit-learn`（RF/聚类/指标）；没有时按 SKILL.md §8 降级，用 numpy 手写并在论文注明实现。
- LaTeX：xelatex（TeX Live / MiKTeX / Tectonic 均可）；中文模板需 ctex + 中文字体。

## 许可

MIT，见 `LICENSE`。
