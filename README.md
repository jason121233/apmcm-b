# APMCM B 题求解技能（apmcm-b）

亚太杯 **B 题专用**求解技能，按真题分布分两条线：

- **工程器物线（主轨，B1–B3 / B1+B4）**：机理建模、外形/膜系/尺寸优化、多物理场耦合、布局与运行策略、方案比选与工程可行性。
- **数据统计线（副轨，B4）**：附件数据的清洗与防泄漏、相关性挖掘、回归、时序预测、风险评估与聚类分类；也用于器件题的数据标定。

给 DSH（DeepSeek Harness）用；与 `ultramath` 互补（通用流程），A 题见 `apmcm-a`。

> **真题事实**：2020–2025 共 7 道 B 题，5 道是器件/物理场（2021 热辐射器、2022 高铁气动、2023 温室、2024 空调、2025 辐射制冷膜），1 道政策经济量化，1 道纯数据（2024 中文赛洪水）。**英文赛近五年 B 题全是工程器物**。所以默认按工程题准备；器件题附带的实验数据是"配件"，不是让你改做数据题。

## 安装

```powershell
# Windows
Copy-Item -Recurse -Force .\apmcm-b "$env:USERPROFILE\.dsh\skills\apmcm-b"
```

触发词：APMCM / 亚太杯 / B 题 / 外形优化 / 多物理场 / 传热 / 气动 / 膜系 / 时序预测 / 风险评估。

## 目录

```
apmcm-b/
├── SKILL.md               # 入口：真题画像、判型（含 B1+B4 混合）、五阶段门禁、六条硬口径
├── 模型库/                # B01–B20（B01–B14 工程主轨 / B15–B20 数据副轨），按需读 1–3 篇
├── templates/
│   ├── 求解/              # 框架设计（含真题参照）、推导、符号表、参数来源、数据核检、数据参数映射、降级声明、验证/优化表、运行说明与 requirements
│   │   └── 问题X_时序求解.py  # B4 纯标准库骨架：扩展窗回测 + 4 基线 + 指标表
│   ├── 审稿/              # 三席盲评评分卡（七维，含工程可行性维）
│   └── 论文/              # 中文赛 / 英文赛 LaTeX 模板 + 编译说明
├── scripts/
│   ├── verify_b.py        # 13 项确定性门禁（退出码 0/1/2/3）
│   ├── validate_skill.py  # 包体检：必需文件 / B01–B20 连续 / 三方版本一致 / 引用落位 / py_compile
│   ├── ai_taste.py        # 文风体检：AI 套话 / 连接词 / 句式 / 段落均匀度（中英文自动选语言）
│   ├── consistency.py     # 跨位置一致性六判据（措辞/区间/溯源/引文/表格/claim）
│   ├── freeze_stamp.py    # 生成 % frozen-source: <path> sha256:<hex> 溯源戳
│   ├── tmm.py             # 多层膜 TMM：R/T/A/1-R 谱（2021/2025 类题；金属基底用 1-R 当发射率）
│   ├── gci.py             # 三套网格 Richardson 外推 + GCI（2022/2023/2024 类题）
│   ├── thermal_network.py # 1D 稳态热阻网络（无 CFD 时的降级建模）
│   └── pareto_tools.py    # Pareto 前沿、超体积、加权排序、支配检查
└── values/thresholds.json # 阈值唯一来源（含 data 节）
```

## 快速开始

```powershell
# 1. 复制模板到赛题目录
Copy-Item -Recurse templates\求解, templates\论文, templates\审稿 <项目目录>\

# 2. 判型后先过 Phase 0 门禁
python "$env:USERPROFILE\.dsh\skills\apmcm-b\scripts\verify_b.py" --root <项目目录> --phase frame

# 3. 编码后
python "$env:USERPROFILE\.dsh\skills\apmcm-b\scripts\verify_b.py" --root <项目目录> --phase solve

# 4. 论文写完（最严格）
python "$env:USERPROFILE\.dsh\skills\apmcm-b\scripts\verify_b.py" --root <项目目录> --phase paper

# 5. 文风单独体检（paper 门会自动跑；正文确实过短才用 --soft aiTaste）
python "$env:USERPROFILE\.dsh\skills\apmcm-b\scripts\ai_taste.py" --dir <项目目录>\论文
```

## 计算脚本（工程主轨）

```powershell
# 多层膜：层序 name,n,k,厚度nm；基底折射率 1.5
python scripts\tmm.py --layers "TiO2,2.35,0,140;SiO2,1.46,0,260" --ns 1.5 --lambda 400:2000:50 --out 求解\结果\tmm.csv

# 网格无关性：同一监测量在三套逐次加密网格上的值
python scripts\gci.py --fine 0.281 --medium 0.283 --coarse 0.291 --ratio 2 --out 求解\验证\gci.csv

# 1D 热阻网络：nodes.csv(name,heat_W,fixed_C) + links.csv(a,b,R_K_per_W)
python scripts\thermal_network.py --nodes 求解\nodes.csv --links 求解\links.csv --out-dir 求解\结果
```

脚本都是纯标准库（无 numpy 也能跑）；结果要进 `结果/` 与 `冻结数字.json`，论文写清版本与输入参数。

### 论文溯源戳

```powershell
# 表/引文上一行插入：% frozen-source: 求解\结果\tmm.csv sha256:<hex>
python scripts\freeze_stamp.py 求解\结果\tmm.csv

# 然后跑 paper 阶段门禁，哈希不符会 FAIL
python scripts\verify_b.py --root . --phase paper
```

大表（≥12 个数）与引文块（≥3 个数）没有戳就阻断；手填表写 `% frozen-source: manual`。`求解/claim映射表.csv` 记录"文中数字 → 冻结键"，由 `consistency` 校验。

## 门禁查什么

| 检查 | 内容 | 阻断 |
|---|---|---|
| artifacts | 各阶段产物齐全；框架设计缺题型/核心量/递进表/命题树任一 FAIL、缺"真题参照"WARN；**每个 `求解/问题X/` 都要有自己的 `.py`**、全项目 `py_compile`；结果 CSV 非空；`运行说明.md`/`requirements.txt` 缺失只 WARN | 是 |
| placeholders | `\ph{}`、TODO、模板示例数字残留（`.tex` 注释行不计；TODO 类在 frame 阶段只告警；数据文件里的示例数字只告警） | 是 |
| numbers | 论文数字与 `求解/冻结数字.json` 一致（支持千分位/科学计数法；摘要支持 `\section*{摘要}`） | 是（缺失）/ 接近不等给 WARN |
| figures | PNG 有效 DPI ≥300，或宽度 ≥1800 px，或无 DPI 元数据且 ≥900 px；论文目录图 >12 / 表 >10 / 页 >25 给 WARN | 是（缺 Pillow 时 SKIP，退出码 3） |
| latex | `论文.log` 中 `!` 错误行 = 0、交叉引用无 undefined；缺 `.aux` 提示未跑第二遍 | 是 |
| consistency | 论文与 `求解/` 的六类跨位置冲突：绝对化措辞与 <95% 同句、区间算术、`frozen-source` 哈希（仅限项目根内）、大表/引文溯源、claim 映射表 | 是 |
| aiTaste | 按主导语言判定（中文 ≥200 字且 1 字≈2 词折算后仍多于英文词数；`--language zh|en` 可强制）：AI 套话 24 条（英文）/20 条（中文）、句首连接词 >8 次、句式/整句重复、段落过于均匀，四类扣分后 <80 FAIL；正文过短 SKIP | 是（paper 阶段） |
| units | 符号表 ≥8 行且含单位/量纲列 | 是 |
| params | 参数来源表 ≥10 行、来源合法、"假设"≤30%（B4 自动跳过） | 是 |
| engineering | 降级声明四字段、守恒残差 ≤2%、初值 ≥3 与算法 ≥2、Pareto ≥5 点（B3 必交，B1/B2 缺则 WARN）、网格无关性 ≤2%（B2 必交；B4 自动跳过） | 是（按题型） |
| data | 数据核检六项、回测 ≥3 折（须有"折"列）、模型 ≥3（含基线）、指标列 ≥2、区间表；主模型未跑赢基线、缺失率 >30% 给 WARN；B1+B4 查数据→参数映射表 | 是（B4/混合） |
| perf | 至少一张"方案/方法/模型对比"结果表（≥2 行；B4 可用 `验证/模型对比.csv`） | 是 |
| review | 三席七维齐、每维权重等于契约、每维有证据、权重和 = 1、`weighted_total` 与机器算差 ≤0.5、卡内 `seat` 与文件名一致；单席 <70 不通过、`blocking` 非空或 `verdict=fail` 即 FAIL、同维席间差 >20 重评、一等奖档要求无单维 <70、三席逐维全同只 WARN | 是（review 阶段） |

退出码：`0` 全过 / `1` 阻断 / `2` 参数或目录错误 / `3` 缺依赖（结果未验证，**不算通过**）。`--soft <检查>` 仅 `paper` 阶段：该检查 FAIL 降 WARN、证据照打；其他阶段传 `--soft` 直接退出码 2（请用 `--skip`）。

## 环境

- Python ≥3.10；`numpy`/`matplotlib`/`Pillow` 用于画图与 DPI 校验；`scipy` 可选。
- 数据副轨可选：`pandas`、`statsmodels`、`scikit-learn`；缺失时按 SKILL.md §8 降级。
- LaTeX：xelatex（TeX Live / MiKTeX / Tectonic）；中文模板需 ctex + 中文字体。

## 许可

MIT，见 `LICENSE`。
