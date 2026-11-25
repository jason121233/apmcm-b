# 论文模板使用说明（apmcm-b）

## 1. 选哪个模板

| 赛项 | 模板 | 编译 |
|---|---|---|
| APMCM 英文赛（11 月） | `论文_en.tex` | `xelatex 论文.tex` 两遍 |
| APMCM 中文赛项（6 月） | `论文_zh.tex` | `xelatex 论文.tex` 两遍（需 ctex + 中文字体） |

复制到 `PROJECT_ROOT/论文/` 后再改，**不要直接改技能目录里的模板**。

## 2. 硬规则

- Summary 必须在第一页；**不设目录**（模板已无 `\tableofcontents`）。
- 图题在下、表题在上；图内不放标题（标题只写 `\caption`）。
- 场分布图必须有 colorbar 与量程；几何图必须标尺寸。
- 正文用 `\cref` 做交叉引用（模板已在 `hyperref` 之后加载 `cleveref`），编号交给 LaTeX；`\ref` 也可。
- 占位符 `\ph{...}` 一律替换；`verify_b.py` 会检测残留并判 FAIL。
- 模板里的示例数字（0.281 / 17.8 / 0.042 / 79.5 / 86.2）是**假的**，必须换成 `求解/冻结数字.json` 里的真实值。

## 3. 编译

```powershell
xelatex 论文.tex
xelatex 论文.tex      # 第二遍补齐交叉引用与页码
```

检查日志：`论文.log` 中以 `!` 开头的错误行必须为 0：

```powershell
python "$env:USERPROFILE\.dsh\skills\apmcm-b\scripts\verify_b.py" --root . --phase paper
```

## 4. 没有 TeX 怎么办

按 SKILL.md §8 降级：交 `.tex` + 编译命令 + 在 `求解/运行说明.md`（模板 `templates/求解/运行说明.md`）写明"本机未安装 TeX，未编译"，门禁加 `--allow-missing compile`。禁止伪造 PDF。

推荐安装方式（任选其一）：TeX Live（完整）、MiKTeX（Windows 图形安装）、Tectonic（单文件，首次编译自动拉包但需要网络）。

中文字体缺失时：`ctexart` 加 `fontset=fandol` 用 TeX Live 自带字体：

```latex
\documentclass[11pt,a4paper,UTF8,fontset=fandol]{ctexart}
```

## 5. 图表

- 图片放 `论文/figures/`，命名用英文小写下划线（`field_temperature.png`），不要中文名。
- 生成图时 `dpi=300, bbox_inches="tight"`，图内不写 `set_title`。
- 场分布图统一色标（`viridis` 或 `cividis`），同一物理量的不同方案要用同一量程，否则不可比。
- 对比图统一裁同一区域；优化前后几何图用同一视角与比例尺。

## 6. 参考文献

英文赛用 IEEE 或 APA（全文统一一种）；中文赛项用 GB/T 7714-2015。物性/关联式必须引到表号或页码；软件（OpenFOAM/Fluent/MATLAB）要给版本与求解器设置。
