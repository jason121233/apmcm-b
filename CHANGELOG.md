# CHANGELOG

## 1.4.1 — 2026-11-25

对照 C 题 `4e298d7` 的补修（C 上轮"测完"实为两组自造样本，两个真 bug 在本轮暴露）：逐条核查 B 是否有同款。

- **修了：混合语言"假绿"（B 确实中招）**。1.4.0 的 `analyze` 是"中文 ≥200 字优先"，一篇 3480 词英文论文只要夹 272 字中文图注就整体判 `lang=zh`：中文词表在英文正文上一条不命中 → PASS。现改为按主导语言判定：中文 ≥200 字**且**按 `zhCharToWordRatio` 折算后仍多于英文词数才走中文规则。折算系数取 2 而不是 C 的 3——实测 456 词英文 + 238 字图注，×2=476>456 已误判中文，×3 更严重；1 个汉字的信息量本就约等于 1–2 个英文词。
- **新增 `--language auto|zh|en`**：强制语言仍受 200 字/词下限约束（`--language zh` 跑纯英文稿 → SKIP，不会被 0 字中文洗成 PASS）；低于下限一律 SKIP，不豁免。
- **核查但未改：段落边界（B 没有这个 bug）**。C 的 `extract_prose_en` 逐行丢空行、全篇并成一段，导致"段落过匀"永不触发。B 的 `strip_tex` 保留空行、`_paragraphs` 只按空行切段、段内单换行折空格——用 204 词、5 段、80 列硬折行的样本走完整 `ai_taste.py` CLI 实测：`paragraphs=5`、标准差 5.5、命中"段落过于均匀 −10"，退出码 0。**但 1.4.0 的测试只验到 `paragraphs==1`，没验"多段硬折行仍命中扣分"**，本轮补了走 `analyze()` 的完整路径回归，防以后静默退化。
- **核查但未改：中文"一行一段"（B 也没有）**。中文同样按空行切段、段内换行折空格，3 段硬折中文实测 `paragraphs=3`；C 保留的老行为在 B 不存在。
- **词表微调**：移出单字形容词 `multifaceted`（4 次命中就 −24 跌破 80 的误报源，C 也把它列为待观察），换入 `a myriad of`；`pivotal role` 保留（与 `plays a crucial role` 同族的套话）。
- **测试**：`test_ai_taste.py` 14 → 21 项（新增英文主导含中文图注、中文主导含英文术语、`--language zh/en` 不豁免下限、强制英文命中、硬折行多段走完整路径、中文硬折行分段），全包 **69 项全过**；`validate_skill.py` 0 fail。
- **未做（如实说明）**：B 没有真实英文论文语料可校准，只有官方模板（英 90 / 中 100）与合成样本，**误报率未标定**；赛事期间若命中集中在 `pivotal role` 这类合法短语，按 `values/thresholds.json` 的 `phrasePenaltyEn` 调低或移出词表，不要动 `minScore` 掩盖。

## 1.4.0 — 2026-11-25

同步 C 题 `dsh-ultramath 0.7.5` 的"英文论文真正参与判定"改造：B 题英文赛论文此前没有任何文风机器判据，这轮补上第 13 项门禁。

- **新增 `scripts/ai_taste.py`（纯标准库）**：中英文自动选语言——中文 ≥200 字走中文规则（20 条套话词表），否则英文 ≥200 词走英文规则（24 条 AI/PR 套话，刻意不收 `robust`/`holistic`/`leverage` 这类合法学术词）；两者都不足才 SKIP（正文过短，不可判定）。四类扣分：套话每处 −6（英文）/ −4（中文），单类上限 60；句首连接词 8 次内不罚、超出每次 −2、上限 20；句首 4 词重复 ≥3 组 −3、整句原样重复 ≥2 次 −6，合计上限 45；≥3 段且每段 ≥25 词时词数标准差 <15 扣 10（中文按 ≥80 字、标准差 <50）。总分 <`minScore`（80）FAIL。段落均匀度只扣 10 而不是 20：本包英文模板自测原本恰好 80 分（5 段 27–58 词，标准差 11.5），技术写作段落长度接近是常态，扣满 20 会把合规稿压到边界；改后模板 90 分。
- **修掉 C 同款两个实现坑**：`.tex` 按 80 列硬换行会被当成"多个短段落" → 段内单换行折成空格、只按空行分段；按 `\n` 切句会把一句劈碎 → 英文按句末标点切、中文按 `。！？` 切，`Fig. 3` / `Eq. 12` / `et al.` / `e.g.` 等缩写不误切。另：`--dir` 与文件列表同时给直接退出码 2（避免误判分析范围）。
- **接入 `verify_b.py` 第 13 项 `aiTaste`（paper 阶段）**：从 `论文.tex|main.tex|paper.tex` 沿 `\input` 递归取同一文件集；FAIL 时打印分数、阈值与扣分明细；脚本缺失/损坏给可读 FAIL。文风检查不改变"内容对错"的判定，只作质量提示，重跑不改数字。
- **`--soft`（paper 门专用）**：`--soft <检查>` 把该检查的 FAIL 降为 WARN（前缀 `[soft]`，证据照打，退出码不受影响）；非 paper 阶段传 `--soft` 直接退出码 2 并提示改用 `--skip`。设计口径与 C 题 `gates.py paper --soft` 一致：降级要留痕，不能静默当通过。
- **阈值落盘**：`values/thresholds.json` 新增 `aiTaste` 节（`minScore`/`zhMinChars`/`enMinWords`/各类扣分与上限/段落阈值），`note` 写明"降级须摘要注明"；`verify_b.DEFAULT_CFG` 同步（阈值文件坏掉时行为可预期）。
- **文档同步**：SKILL §3 Phase 3 门禁、§5.2 脚本表、§6 文风约束、§7 交付清单（13 项 + `aiTaste` 单跑）；README 目录树/快速开始/门禁表/退出码；B14 两处"12 项"→"13 项"并补文风项；`validate_skill.py` 必需文件与脚本白名单加入 `ai_taste.py`。
- **未同步（C 专有）**：`bench_apmcm` 的 `find_spec("PIL")` 桩判定问题在 B 不存在（`check_figures` 本就是真实 `from PIL import Image` 并捕获 ImportError，桩环境会走依赖缺失路径）；`review_loop`/`presets`/`cordis.patch` 结构 B 没有。
- **测试**：新增 `scripts/tests/test_ai_taste.py` 14 项（英文干净/套话/连接词/重复/段落均匀/硬换行单段/缩写不切句/LaTeX 命令忽略；中文干净/套话；语言选择与 SKIP；CLI 互斥与空输入），全包 **62 项全过**；`--soft aiTaste` 端到端实测 FAIL(1) → WARN(0)，非 paper 阶段 `--soft` 退出码 2。

## 1.3.2 — 2026-11-25

对照 C 题 `dsh-ultramath 0.7.3 → 0.7.4` 深度审查报告（35 条缺陷）逐条比对，只修 B 题同样中招的项。核心功能与判型口径不变。

- **claim 搜索越界（C#11 同类）**：`consistency._check_claims` 原来 `solve_dir if exists else workspace.rglob`，论文放 `%TEMP%` 时会捡到机器上别人的 `letter_claims.csv` + `冻结数字.json` 而产生假通过/假冲突 → 新增 `_claim_roots`，只在 `求解/` 与论文目录搜，不再全 workspace 递归。
- **读取编码与换行（C#9/#20/#25 同类）**：`verify_b.read_text` 与 `consistency._read_text` 原来只有 utf-8/utf-8-sig/gbk 且不归一行尾 → BOM → utf-8 → gb18030 → gbk → replace 的降级链，并把 `\r\n`/`\r` 统一成 `\n`（哈希戳与正则不再因 CRLF 失配）。
- **坏阈值静默回落（C#8 同类）**：`load_cfg` 原来 `except JSONDecodeError: return DEFAULT_CFG`（`awardScore` 改坏仍按 85 判）→ 返回 `(cfg, warnings)`，缺节/非对象/坏 JSON 都进 `[WARN]` 与报告 `config_warnings`，不再假装读到了配置。
- **`--root` 误判（C 同类）**：给错目录时列出候选 skill/project 根，而不是只说一句 invalid。
- **摘要锚点（C#12 同类）**：原来只认 `\section*{Summary|Abstract|摘要}` 与 `abstract` 环境，`\vspace{1em}`、`\input{0.摘要.tex}` 的数字被算进摘要 → 加 `summary` 环境、独立 `摘要/abstract/summary` tex 纳入、剥掉版式命令参数。
- **`\input` 不递归（C#13 同类）**：`check_numbers`/`check_figures` 表数/`consistency` 原来扫 `论文/**/*.tex` 全部，备份稿与旧草稿会让"数字出现过"假通过或假冲突 → `collect_paper_tex`/`_iter_tex_files` 从 `论文.tex|main.tex|paper.tex` 沿 `\input/\include` 递归，找不到主文件才退回全部。
- **`\input` 文件名带点（C#13 同类）**：`\input{5.1.问题1建模}` 被 `Path.with_suffix` 切成 `5.1.问题1.tex`，递归直接断掉 → 非 `.tex` 结尾时直接拼 `.tex`（`5.1.问题1建模.tex`），显式带后缀的 `\include{chap2.tex}` 不再重复拼接。
- **工作区解析（C#7 同类）**：`--root` 指向只放题面的目录、产物在 `<题号>/` 时原来直接报"不像项目" → 新增 `resolve_root`，根下唯一带 `求解/` 或 `论文/` 标记的子目录自动下沉并打 `[INFO]`；多个候选仍要求显式 `--root` 并列出候选。
- **claim 列名歧义**：`文中位置,文中数字,冻结键` 这种表头原来把"第3段"当成文中数字，拿 3 与 `cd_opt` 比对造成假冲突 → 优先选含"数字"且不含位置/说明/来源的列，其次才是"文中/信中"。
- **Phase 2.5 口径**：SKILL 写了分歧率判定但既无产物也无门禁 → 明确为人工流程，结论与仲裁证据写进 `审稿/修复记录.md`，不再暗示有机器判定。
- **评分卡宽松（C#10 同类）**：原只查权重和、分数区间、`blocking`/`verdict`，一张 `{"model":{"score":100,"weight":1}}` 也能 100 分 → 现在强制七维键集（缺/多即 FAIL）、逐维权重等于 `review.dimensions`（±0.01）、每维证据 ≥4 字符（"good/bad/无"WARN）、`weighted_total` 与机器算差 >0.5 FAIL、卡内 `seat` 与文件名不符 FAIL、bool 不当分数、`award` 档要求无单维 < `awardDimensionFloor`（70），三席逐维分数全同 WARN"独立性存疑"。
- **coding 只看目录（C#4 同类）**：原来只要全项目有一个 solver → 现在每个 `求解/问题*/` 目录都必须有自己的 `.py`（同一脚本覆盖多问就放 `问题1/`），并把该规则写进 SKILL §3 Phase 2 与 README 门禁表。
- **流程断链（C#22 同类）**：`templates/论文/README.md` 让写 `运行说明.md`，但 SKILL 与门禁从不要求、也无模板 → 新增 `templates/求解/运行说明.md`（环境/依赖/运行顺序/随机种子/未运行项）与 `templates/求解/requirements.txt`，artifacts 缺失给 WARN，SKILL §3/§7 列明。
- **版本载体与包体检（C#15/#24 同类）**：新增 `scripts/validate_skill.py`——必需文件清单、模型库 B01–B20 连续、`SKILL.md`/`thresholds.json`/`CHANGELOG.md` 三方版本一致、文档 `$SKILL_ROOT` 引用可落位、`.gitattributes` 存在、脚本逐个 `py_compile`；退出码 0/1/2，支持 `--json`。
- **跨平台换行（C#26 同类）**：新增 `.gitattributes`（`* text=auto eol=lf`，二进制标记 png/jpg/pdf/ttf/otf/zip），不做全仓 renormalize 以免大 diff。
- **口径文档同步**：评分卡模板与 B14"六维"→"七维"（表里本来就是 7 行）；B14 判定补"每维证据、85 且无单维 <70、三席全同 WARN"；SKILL §4 增第 ⑥ 条"评分卡七维契约"（五条 → 六条）；SKILL §3 Phase 4、§5.2 脚本表、§7 交付清单、README 门禁表/目录树同步。
- **阈值落盘**：`values/thresholds.json` 的 `review` 节写入 `dimensions`（七维权重）与 `awardDimensionFloor`，`note` 改写为可执行口径（此前代码有值但 JSON 没有，改阈值的人看不到契约）。
- **未变**：`test_consistency.py` 的 `if __name__` 本就在文件末尾；`templates/论文/README.md` 未提 `verify_template.py`（本包无此脚本）；`--expect` 不存在（`check_latex` 本就是上限语义）——C 报告对应条目不适用，未做无意义改动。
- **测试**：新增 `scripts/tests/test_gates.py` 17 项（七维契约 8 项：合法卡/缺维/权重漂移/缺证据/bool/手填总分/串席/award 单维/三席全同；每问求解脚本 1 项；claim 越界与列名 2 项；`\input` 带点 2 项；工作区解析 3 项），全包 48 项全过。

## 1.3.1 — 2026-11-25

全仓深度审查修复（逻辑矛盾 / 规则冲突 / 边界遗漏 / 参数不匹配 / 安全）。规则口径不变，只修缺陷。

- **门禁与文档对齐**：
  - Phase 0 原文写"五项齐全"但代码只查文件存在 → 现在题型/核心量/递进表/命题树四项缺一 FAIL，真题参照 WARN（与 SKILL §3 一致）。
  - Phase 2 原文写"py_compile 通过、产物非空"但未实现 → 新增 `求解/**/*.py` 逐个 `py_compile`、结果 CSV 只有表头即 FAIL。
  - Phase 4 原文写"同维席间差 >20"但代码算的是总分极差 → 改为逐维度比对；`blocking` 非空 / `verdict=fail` 现在 FAIL（之前会被高分抵消）；权重/分数非数字不再崩栈。
  - `maxErrorLines / nearTolerance / maxMismatch / seats / requireInterval / gridIndependenceMaxRelChange / maxTrainMissingShare / minNaiveImprovement` 这些声明了却没接线的阈值全部接入代码。
- **误杀修复**：
  - 模板自身的符号表（单位含 `^{-1}`）被 consistency 判成"13 个数字的大表" → 计数时剔除上下标/引用/占位符/列格式里的数字。
  - 模板头部 `% 占位符 \ph{...} 必须替换` 注释被 placeholders 判成残留 → `.tex` 的 `\ph{`/中文占位只扫非注释部分；`占位(?!符)` 不再命中"占位符"。
  - 示例数字按数字边界匹配（`17.8` 不再命中 `117.8`/`17.85`），且从模板 `冻结数字.json` 自动读取；数据文件（csv/json）里的示例值只告警，散文/代码里才 FAIL。
  - TODO/待定类标记在 frame 阶段只告警，solve 起才阻断。
  - 绝对化措辞去掉 `entire/entirely/全面`（用户口径里没有，且误杀率高）；工程术语豁免扩到 `fully coupled/implicit`、`full width/factorial/range` 等。
- **边界遗漏**：
  - `numeric_tokens` 支持千分位（`1,085` / `1\,085` / `1{,}085`）与科学计数法；摘要识别加 `\section*{摘要}`。
  - 回测表没有"折"列时原来按行数冒充折数 → 现在 FAIL；模型对比表没有"模型"列 → FAIL。
  - B4 骨架的真实产物路径（`求解/验证/`、`求解/图片/`）与门禁读取路径不一致 → 门禁同时接受 `求解/问题X/验证/`，B4 的 EDA 图按契约放 `求解/图片/`；骨架改为按脚本位置定位目录、补出 `结果/方案对比.csv`（否则 perf 必 FAIL）、有 matplotlib 时出 300 dpi 图。
  - `check_perf` 关键词加"模型"，B4 的 `验证/模型对比.csv` 可顶替方案对比表。
  - 图表配额只数 `论文/` 下的图（过程图不占配额）；新增表 ≤10、页 ≤25（从 `.log` 读）告警；缺 `.aux` 提示未跑第二遍。
  - 区间算术支持负差值 `(-0.061, -17.8%)`；`Fig. 3` 这类缩写不再切断句子；`\SI{50.07}{\percent}` 也能识别。
  - frozen-source 戳：路径可含空格；戳写在表体内部也算；只允许指向项目根以内（`../../` 越界 FAIL）。
  - `SKIP_DIRS` 改为只在 root 顶层跳过 `scripts/templates/模型库/values`，`求解/问题1/scripts/` 这类项目子目录不再被漏扫。
- **安全**：`consistency.py` 缺失或语法损坏给可读 FAIL 而非 traceback；溯源戳越界拒绝读取。
- **模板/文档**：`\cref` 需要的 `cleveref` 补进两份 tex 模板（之前 README 让用 `\cref` 但模板没加载）；评分卡示例总分 84.9 → 84.8（算术）；降级声明合成不确定度 ±24% → ±23%（√529）；`问题X_求解.py` 参数表路径错指项目根 → 改为 `求解/`；缺 numpy/matplotlib 给可执行提示；pareto 示例列名改为模板真实列名、`--check` 顺序修正；SKILL §0 `--root ..` 方向写反已改；B14 守恒口径 1.5% → 2% 与门禁一致。
- **测试**：`test_consistency.py` 31 项；合成 B1 工程四阶段与 B4 工程 solve 阶段端到端通过（B4 在无 matplotlib 环境仍产出全部 CSV）。

## 1.3.0 — 2026-11-24

同步 C 题 `verify_all` 的第八项 `consistency` 到 B 题（`verify_b.py` 检查项 11 → 12）。防的是"单个数字都对、两处不是同一个数"。

- **新增 `scripts/consistency.py`（六判据）**：①`full/fully/complete/100%/全部/完全/彻底` 与 0–95% 的百分数同句即 FAIL，`fully developed` / `完全混合` / `完全湍流` / `充分发展` 等工程术语豁免；②`from A to B (C, P%)` 与中文"从 A 降至 B（C，P%）"须满足 $C\approx A-B$、$P\approx C/A$，容差 0.5%、绝对下限 0.001（适配 0.x 工程量）；③`% frozen-source: <path> sha256:<hex>` 哈希须与源文件当前内容一致；④含 ≥12 个数的 `table/table*/longtable` 须有溯源戳或 `manual`；⑤含 ≥3 个数的 `quote` 块须有溯源声明；⑥`claim映射表.csv` 的"文中数字"须等于冻结键。
- **新增 `scripts/freeze_stamp.py`**：生成 `% frozen-source: <path> sha256:<hex>`，供大表与引文粘贴。
- **B 题适配**：冻结数字同时支持 B 原生扁平 `{"cd_opt":0.281}` 与嵌套 `{value,unit}`；claim 默认文件名扩为 `claim映射表.csv`、`数字核对.csv`、`表18_信函数字核对.csv`、`letter_claims.csv`、`claims.csv`、`信中数字核对.csv`；带"示例/sample"的模板行跳过校验，避免替换冻结数字后被样板卡住。
- **门禁接线**：`verify_b.py` 在 `latex` 与 `review` 之间插入 `consistency`（paper 阶段），缺脚本/无论文/崩溃分别给 WARN/FAIL；`values/thresholds.json` 新增 `consistency` 节（`absoluteMaxPercent=95`、`arithmeticTolerancePct=0.5`、`arithmeticAbsFloor=0.001`、`quoteNumberThreshold=3`、`tableStampMinNumbers=12`、`claimFiles`）。
- **模板**：新增 `templates/求解/claim映射表.csv`（`0.281→cd_opt` 等 3 行示例）。
- **测试**：新增 `scripts/tests/test_consistency.py` 25 项，覆盖绝对化措辞/术语豁免（含 full load）/中文区间/数学模式区间/端点未同步/哈希失配/大表无戳/manual 放行/手抄引文/扁平与嵌套冻结键/示例行跳过。
- **文档**：SKILL.md 增 §5.3 六判据与 `freeze_stamp.py` 用法、§6 溯源约束、§7 交付项；README 增 consistency 行与溯源示例；B14 检查清单补 `frozen-source` 与 claim 表。

## 1.2.0 — 2026-11-24

按真题分布改成"工程主轨 + 数据副轨"，并补齐工程计算工具与论文页数约束。

- **定位重排**：新增真题画像表（2020–2025 共 7 题：5 器件/物理、1 政策量化、1 数据），明确英文赛近五年 B 题全是工程器物；SKILL.md 判型第一步改为"有没有具体器物"，CSV 只作配件。
- **混合题**：新增 `B1+B4` 判型（器件 + 实测数据），规定数据只用于参数标定与留出验证，并写入第五条硬口径"器件优先"；B01 决策树与开局动作同步改写，新增"见 CSV 就判 B4"陷阱。
- **混合题门禁**：`verify_b.py` 对 `+B4` 题要求 `求解/数据参数映射.csv`（测点/参数/标定方法/置信区间，≥2 行），缺则 FAIL；新增同名模板。
- **配额告警**：正文图 >12 张给 WARN（`figures.maxFigures`）；数据核检模板空白 ≥5 处给 WARN。
- **新增三个计算脚本**（纯标准库）：`tmm.py`（多层膜正入射 TMM，R/T/A 谱，2021/2025 类题）、`gci.py`（三套网格 Richardson 外推 + GCI 判定）、`thermal_network.py`（1D 稳态热阻网络，无 CFD 降级建模）。SKILL.md 增脚本表与命令示例，降级表补"无网格/无算力"路径。
- **论文侧**：B14 新增 25 页预算表（各章页数与图 ≤12/表 ≤10 配额）、提交前 10 项检查清单、混合题章节安排；框架设计模板新增"§0 真题参照"。
- **门禁**：`verify_b.py` 在 frame 阶段对"框架设计缺真题参照"给 WARN（不阻断）；`values/thresholds.json` 版本升 1.2.0。
- **时间表**：补 4 人分工（M 建模 / C 编程 / V 验证 / W 写作）与 3 人合并方案，Day1 增 5 分钟环境自检。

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
