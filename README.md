# apmcm-b · 亚太杯 B 题求解技能

**给 DSH 的 B 题专用技能，按真题分布准备：工程器物为主，数据统计为辅。** 先判型（单场器件 / 多物理场 / 布局系统 / 数据题 / 混合），再按「框架 → 求解 → 论文 → 评审」推进；参数来源、降级声明、多目标口径和防泄漏都有脚本检查。

> [!WARNING]
> **不能直接用于竞赛提交。** 本技能是流程、模板与检查工具，不生产可直接提交的参赛作品。生成的文字、代码、图表与论文必须由参赛者独立理解、复核、重算并改写完善；直接提交生成内容可能违反竞赛规则与学术诚信要求。各赛事对 AI 工具的规定不同，**使用前请以当届官方规则为准**。

[快速开始](#快速开始) · [English](#english)

## 为什么 B 题按"工程题"准备

2020–2025 的 7 道 B 题里，5 道是器件或物理场（热辐射器、高铁气动、温室、空调、辐射制冷膜），英文赛近五年 B 题全是工程器物。所以默认走工程线：机理建模、外形 / 膜系 / 尺寸优化、多物理场耦合、布局与运行策略、方案比选与可行性。器件题附带的实验数据用来标定参数，不是让你改做纯数据题。

纯数据题（B4）单独成线：清洗与防泄漏、相关性、回归、时序预测、风险评估、聚类分类。

## 功能

| 模块 | 内容 |
| --- | --- |
| 判型 | B1 单场器件 / B2 多物理场 / B3 布局系统 / B4 数据（B4-1 时序、B4-2 关联、B4-3 风险分类）/ B1+B4 混合 |
| 20 篇模型库 | B01–B14 工程主轨，B15–B20 数据副轨 |
| 求解骨架 | 框架设计、推导、符号表、参数来源、数据核检、数据参数映射、降级声明、验证与优化表、运行说明 |
| 计算脚本 | 多层膜 TMM、网格无关性 GCI、1D 热阻网络、Pareto 工具（纯标准库） |
| 论文模板 | 中文赛 / 英文赛 LaTeX 模板 + 编译说明 |
| 确定性门禁 | `verify_b.py` 13 项，按 `--phase frame/solve/paper/review` 逐级启用 |
| 文风体检 | `ai_taste.py`：AI 套话、连接词、句式重复、段落均匀度，中英文自动判定 |
| 一致性检查 | 绝对化措辞、区间算术、溯源哈希、引文与大表、claim 映射 |

## 快速开始

**环境**：DSH（技能机制）；Python ≥3.10；`numpy` / `matplotlib` / `Pillow` 用于画图与 DPI 校验；LaTeX（`xelatex`）。Windows 用 PowerShell / `pwsh`。

**安装**

```bash
git clone https://github.com/jason121233/apmcm-b.git
mkdir -p ~/.dsh/skills
cp -r apmcm-b ~/.dsh/skills/apmcm-b
```

Windows：

```powershell
Copy-Item -Recurse -Force .\apmcm-b "$env:USERPROFILE\.dsh\skills\apmcm-b"
```

新建 DSH 会话后，技能 `apmcm-b` 应可见。触发词：APMCM / 亚太杯 / B 题 / 外形优化 / 多物理场 / 传热 / 气动 / 膜系 / 时序预测 / 风险评估。

**第一次使用**

```bash
# 1. 复制模板
cp -r ~/.dsh/skills/apmcm-b/templates/求解 ./求解
cp -r ~/.dsh/skills/apmcm-b/templates/论文 ./论文
cp -r ~/.dsh/skills/apmcm-b/templates/审稿 ./审稿

# 2. 判型后过 Phase 0
python ~/.dsh/skills/apmcm-b/scripts/verify_b.py --root . --phase frame

# 3. 编码后
python ~/.dsh/skills/apmcm-b/scripts/verify_b.py --root . --phase solve

# 4. 论文写完
python ~/.dsh/skills/apmcm-b/scripts/verify_b.py --root . --phase paper

# 5. 单独做文风体检
python ~/.dsh/skills/apmcm-b/scripts/ai_taste.py --dir 论文
```

## 判型与能力覆盖

| 判型 | 典型题目 | 主攻方向 |
| --- | --- | --- |
| B1 单场器件 | 热辐射器、辐射制冷膜 | 能量平衡、膜系 TMM、参数标定 |
| B2 多物理场 | 高铁气动、空调、温室 | 传热 / 流动耦合、网格无关性、降级建模 |
| B3 布局系统 | 设备布置、运行策略 | 多目标优化、Pareto、方案比选 |
| B4 数据 | 洪水、需求预测、风险评估 | 清洗防泄漏、时序回测、聚类分类 |
| B1+B4 混合 | 器件题附带实验数据 | 数据标定 + 机理校准 |

## 门禁查什么

| 组 | 检查 |
| --- | --- |
| 产物 | 各阶段文件齐全；每个 `求解/问题X/` 都要有自己的 `.py`，全项目 `py_compile`；结果 CSV 非空 |
| 占位 | `\ph{}`、TODO、模板示例数字残留 |
| 数字 | 论文与 `求解/冻结数字.json` 一致 |
| 图表 | PNG 有效 DPI ≥300，或宽度 ≥1800 px；图 / 表 / 页数超限告警 |
| LaTeX | `论文.log` 中 `!` 错误行 = 0、交叉引用无 undefined |
| 一致性 | 绝对化措辞、区间算术、溯源哈希、引文与大表、claim 映射 |
| 文风 | AI 套话、连接词、句式重复、段落均匀度；综合分 <80 不通过 |
| 符号 | 符号表 ≥8 行且含单位 / 量纲列 |
| 参数 | 参数来源表 ≥10 行、来源合法、"假设"占比 ≤30%（B4 自动跳过） |
| 工程 | 降级声明四字段、守恒残差 ≤2%、初值 ≥3 与算法 ≥2、Pareto ≥5 点、网格无关性 ≤2% |
| 数据 | 数据核检六项、回测 ≥3 折、模型 ≥3（含基线）、指标 ≥2、区间表；主模型未跑赢基线告警 |
| 对比 | 至少一张方案 / 方法 / 模型对比表 |
| 评审 | 三席七维齐、权重和 = 1、单席 <70 或有阻断项即不通过 |

退出码：`0` 全过 / `1` 阻断 / `2` 参数或目录错误 / `3` 缺依赖（**未验证，不算通过**）。

## 目录

```
apmcm-b/
├─ SKILL.md              # 入口：真题画像、判型、六条硬口径、阶段门禁
├─ 模型库/               # B01–B20（工程 B01–B14 / 数据 B15–B20）
├─ templates/
│  ├─ 求解/              # 框架、推导、参数、数据核检、验证与优化表
│  ├─ 论文/              # 中文赛 / 英文赛 LaTeX 模板
│  └─ 审稿/              # 三席七维评分卡
├─ scripts/
│  ├─ verify_b.py        # 13 项阶段门禁
│  ├─ validate_skill.py  # 包体检
│  ├─ ai_taste.py        # 文风体检
│  ├─ consistency.py     # 跨位置一致性
│  ├─ freeze_stamp.py    # frozen-source 溯源戳
│  ├─ tmm.py             # 多层膜 TMM
│  ├─ gci.py             # 网格无关性
│  ├─ thermal_network.py # 1D 稳态热阻网络
│  └─ pareto_tools.py    # Pareto 前沿与超体积
└─ values/thresholds.json
```

## 计算脚本示例

```bash
# 多层膜：层序 name,n,k,厚度nm；基底折射率 1.5
python scripts/tmm.py --layers "TiO2,2.35,0,140;SiO2,1.46,0,260" --ns 1.5 --lambda 400:2000:50 --out 求解/结果/tmm.csv

# 网格无关性：同一监测量在三套加密网格上的值
python scripts/gci.py --fine 0.281 --medium 0.283 --coarse 0.291 --ratio 2 --out 求解/验证/gci.csv

# 1D 热阻网络：nodes.csv(name,heat_W,fixed_C) + links.csv(a,b,R_K_per_W)
python scripts/thermal_network.py --nodes 求解/nodes.csv --links 求解/links.csv --out-dir 求解/结果
```

脚本都是纯标准库。结果放进 `结果/` 与 `冻结数字.json`，论文里写清版本与输入参数。

## 环境与依赖

- Python ≥3.10；`numpy` / `matplotlib` / `Pillow` 用于画图与 DPI 校验；`scipy` 可选。
- 数据副轨可选：`pandas`、`statsmodels`、`scikit-learn`；缺失时按 `SKILL.md` §8 降级。
- LaTeX：xelatex（TeX Live / MiKTeX / Tectonic）；中文模板需 ctex + 中文字体。
- 技能核心是 Markdown + Python，脚本可脱离 DSH 单独运行；`模型库/` 可直接当资料读。

## 已知边界

赛道偏工程，纯数据题的覆盖面有限；不承诺 CFD–FEA 强耦合、实时控制、超高维全局优化。具体降级路径见 `SKILL.md`。

## 合规使用与免责声明

- **仅限非商业用途。** 采用 PolyForm Noncommercial 1.0.0：个人学习、教学、科研与非营利组织内部使用均可；任何商业用途需事先获得作者书面授权。
- **不得直接提交竞赛。** 生成内容必须经过独立复核与完善，作者不对直接提交、伪造数据或违反赛规的后果负责。
- **遵守赛事规则。** 请核对当届 APMCM 关于 AI 工具、原创性与引用规范的要求，需要声明时如实声明。
- **第三方版权。** 赛题、附件、获奖论文与 LaTeX 模板归各自权利人；本仓库不附带受版权保护的赛题与论文。

## 许可

源码公开，非商业使用。完整条款见 [LICENSE](LICENSE)（PolyForm Noncommercial 1.0.0）。

> 禁止商用的许可证不属于 OSI 定义的"开源许可证"，更准确的说法是 **source-available（源码公开）**。如需商用，请先联系作者获取商业授权。

## English

**apmcm-b** is an APMCM (Asia-Pacific Mathematical Contest in Modeling) Problem B skill for DeepSeek Harness. It follows the real distribution of Problem B — mostly engineering devices and multiphysics, with a data-analysis branch — and drives a four-stage workflow (frame → solve → paper → review). It ships 20 method notes, LaTeX templates, deterministic gates (`verify_b.py`), and pure-standard-library tools for multilayer TMM, grid convergence, thermal networks and Pareto analysis. The notes and scripts also work standalone. **Do not submit generated work directly to a contest** — outputs must be independently reviewed and rewritten. Source-available under the PolyForm Noncommercial License 1.0.0; commercial use requires a separate license.
