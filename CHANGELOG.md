# CHANGELOG

## 1.1.0 — 2026-11-24

补齐数据统计线（B4）的方法层与门禁，修正"B 题=时序预测"的认知偏差。

- **判型扩展**：B4 细分为 B4-1 时序预测 / B4-2 关联与挖掘 / B4-3 风险与分类；决策树改为"先看附件有无数据表"；B01 历年档案更正（2020 归 B4-2，2024 中文赛归 B4-1），并注明英文赛 B 题七成为工程/物理题。
- **模型库新增 6 篇（B15–B20）**：数据清洗与三类泄漏（时间/目标/重复）与 walk-forward 切分；EDA 与相关性（Pearson/Spearman/互信息、CCF 滞后、VIF、OLS 诊断）；时序分解与平稳性（STL、ADF/KPSS、差分、ACF/PACF、结构突变）；预测模型族（三个基线、ARIMA/SARIMA、Holt-Winters、GM(1,1) 全流程与精度等级、RF/XGB、LSTM、选择表）；回测与指标（≥3 折滚动、RMSE/MAE/MAPE/sMAPE/MASE/NSE、区间与覆盖率、DM 检验）；风险评估聚类与分类（重现期 GEV/GPD、期望损失、风险矩阵、K-means/DBSCAN、不平衡与阈值）。
- **SKILL.md 升 1.1.0**：新增 B4 九条必做清单、第四硬口径"时间切分与防泄漏"、B15–B20 索引分组；`模型库` 索引分工程线/数据线；交付清单与降级表增补数据题条目（无 sklearn/statsmodels、样本 <30、无 GPU 的降级路径）。
- **verify_b.py**：新增 `data` 检查项（数据核检六项、回测折数 ≥3 且有时间标记、模型 ≥3 含基线、指标列 ≥2、区间/覆盖率表、EDA 图 ≥3）；B4 自动跳过 params/engineering；artifacts 在 B4 下改为要求 `求解/数据核检.md`。检查项 11 个。
- **thresholds.json**：新增 `data` 节（minBacktestFolds=3、requiredChecklistItems 六项、minModels=3、minEdaFigures=3）。
- **templates**：新增 `求解/数据核检.md`（六项 + 数据版本）、`求解/验证/回测.csv`（F1–F3）、`求解/验证/模型对比.csv`（含基线行与多指标列）、`求解/问题X_时序求解.py`（纯标准库：扩展窗回测 + naive/均值/线性趋势/移动平均 + RMSE/MAE/MAPE/MASE/NSE，改 3 行配置即可跑）。
- **修复**：`templates/求解/框架设计.md`、`问题X_数学推导.md` 原先放在 `求解/` 根下，与门禁要求的 `求解/模型推导/` 不符（照 README 复制会直接 artifacts FAIL），已移入 `求解/模型推导/`。
- **README**：双轨定位、真题事实提醒、目录/检查表/环境同步更新。

## 1.0.0 — 2026-11-24

首个版本，B 题专用技能骨架，含：

- `SKILL.md`：B1–B4 判型、四类必做清单、五阶段门禁、三条 B 题硬口径（参数来源分级 / 降级声明 / 多目标口径）、降级策略。
- `模型库/` 14 篇（B01–B14）：分型、参数化、耦合场、边界与网格、无仿真降级、传热与舒适、气动与噪声、膜系 TMM、多目标 Pareto、参数辨识、敏感性、工程可行性、验证、写作与评审。
- `scripts/verify_b.py`：确定性门禁 10 项（产物、占位、数字、图表、LaTeX、单位、参数来源、工程项、性能对比、评审），退出码 0/1/2/3。
- `scripts/pareto_tools.py`：Pareto 前沿筛选、超体积、归一化加权评分、方案支配关系检查。
- `templates/`：中文/英文论文模板、三席评分卡（六维，含工程可行性维）、求解与验证/优化过程模板（含降级声明、守恒校核、初值与算法、Pareto）。
- `values/thresholds.json`：阈值唯一来源。
