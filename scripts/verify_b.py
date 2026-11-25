#!/usr/bin/env python3
"""apmcm-b :: verify_b.py

APMCM B 题确定性门禁（13 项）：产物齐全与可编译、占位残留、论文数字一致、图片 DPI 与
图表/页数配额、LaTeX 日志、符号单位表、参数来源分级、工程项（降级声明/守恒残差/
初值与算法/Pareto/网格无关性）、方案对比表、B4 数据项、跨位置一致性、文风体检、
三席评分卡。

用法：
  python verify_b.py --root . --phase paper
  python verify_b.py --root .. --phase review --json
  python verify_b.py --root . --phase solve --allow-missing units
  python verify_b.py --root . --phase paper --soft aiTaste   # 只降级该检查，仍打印证据

退出码：0 全过 / 1 有阻断项 / 2 参数或工作区错误 / 3 缺依赖（结果未验证）
阈值唯一来源：../values/thresholds.json（缺省回退到 DEFAULT_CFG）。
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import py_compile
import re
import sys
from pathlib import Path

# 单文件直接运行时，consistency.py 与本脚本同目录；显式加入 sys.path，
# 不依赖 cwd，也兼容从任意目录以绝对路径调用的情形。
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    from consistency import check_consistency as _check_consistency
except (ImportError, SyntaxError) as exc:  # 缺失或语法损坏都给可读失败，不崩栈
    _check_consistency = None
    _CONSISTENCY_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"
else:
    _CONSISTENCY_IMPORT_ERROR = ""

try:
    import ai_taste as _ai_taste
except (ImportError, SyntaxError) as exc:
    _ai_taste = None
    _AI_TASTE_IMPORT_ERROR = f"{type(exc).__name__}: {exc}"
else:
    _AI_TASTE_IMPORT_ERROR = ""

SKILL_ROOT = Path(__file__).resolve().parent.parent

PHASES = {"frame": 1, "solve": 2, "paper": 3, "review": 4}
ALL_CHECKS = ["artifacts", "placeholders", "numbers", "figures", "latex",
              "units", "params", "engineering", "perf", "data", "consistency",
              "aiTaste", "review"]

TEXT_SUFFIX = {".md", ".tex", ".csv", ".json", ".py", ".txt"}
# 数据类文件里的"模板示例数字"只告警：真实结果完全可能恰好等于示例值
DATA_SUFFIX = {".csv", ".json"}
ALWAYS_SKIP = {".git", "__pycache__", "node_modules", ".venv", "venv"}
ROOT_SKIP = {"templates", "模型库", "scripts", "values"}  # 仅在 root 顶层跳过（技能自检时）

PLACEHOLDER_PATTERNS = [
    # (pattern, label, frame 阶段也阻断, 仅扫描非注释部分)
    (r"\\ph\{", "unreplaced \\ph{...} macro", True, True),
    (r"\bTODO\b|\bTBD\b|\bFIXME\b", "TODO/TBD/FIXME marker", False, False),
    (r"待补|待填|待定|占位(?!符)", "Chinese placeholder marker", False, True),
    (r"lorem ipsum", "lorem ipsum sample text", True, True),
]
# 模板里的演示数字（假值）：优先从技能模板 冻结数字.json 读取，缺失时才用内置表
FALLBACK_SAMPLE_NUMBERS = ["0.281", "17.8", "0.042", "79.5", "86.2"]

# 评分卡维度与权重契约：三席必须用同一套（预设/评分卡模板/门禁三方一致）
REVIEW_DIMENSIONS = {
    "summary": 0.10, "assumptions": 0.10, "model": 0.25, "results": 0.20,
    "validation": 0.15, "engineering": 0.10, "writing": 0.10,
}

DEFAULT_CFG = {
    "compile": {"runs": 2, "maxErrorLines": 0},
    "numbers": {"maxMismatch": 0, "nearTolerance": 0.01},
    "params": {
        "minRows": 10,
        "maxAssumptionShare": 0.3,
        "requiredColumns": ["变量名", "符号", "数值", "单位", "来源类型"],
        "allowedSources": ["题给", "文献", "手册", "数据库", "拟合", "假设", "约定"],
    },
    "engineering": {
        "conservationMaxRelResidual": 0.02,
        "minInitialGuesses": 3,
        "minAlgorithms": 2,
        "minParetoPoints": 5,
        "degradationFields": ["是否使用仿真", "替代模型", "误差范围", "适用边界"],
    },
    "units": {"minSymbolRows": 8},
    "data": {
        "minBacktestFolds": 3,
        "requiredChecklistItems": ["样本期", "时间粒度", "缺失率", "异常处理", "泄漏检查", "单位口径"],
        "minModels": 3,
        "minEdaFigures": 3,
        "maxTrainMissingShare": 0.3,
        "minNaiveImprovement": 0.0,
        "requireInterval": True,
    },
    "consistency": {
        "absoluteMaxPercent": 95,
        "arithmeticTolerancePct": 0.5,
        "arithmeticAbsFloor": 0.001,
        "quoteNumberThreshold": 3,
        "tableStampMinNumbers": 12,
    },
    "figures": {"minDpi": 300, "minWidthPx": 900, "maxFigures": 12, "maxTables": 10, "maxPages": 25},
    "verification": {"gridIndependenceMaxRelChange": 0.02},
    "review": {"awardScore": 85, "floor": 70, "spreadRecheck": 20, "seats": 3,
               "awardDimensionFloor": 70, "dimensions": REVIEW_DIMENSIONS},
    "aiTaste": {
        "minScore": 80, "zhMinChars": 200, "enMinWords": 200,
        "phrasePenaltyEn": 6, "phrasePenaltyZh": 4, "phraseCap": 60,
        "connectorFree": 8, "connectorPenalty": 2, "connectorCap": 20,
        "repeatCap": 45, "paragraphPenalty": 10,
        "enParagraphMinWords": 25, "enParagraphStd": 15,
        "zhParagraphMinChars": 80, "zhParagraphStd": 50,
        "language": "auto", "zhCharToWordRatio": 2,
    },
}


def load_sample_numbers() -> list[str]:
    """模板演示数字：读技能 templates/求解/冻结数字.json，避免两处维护。"""
    values: list[str] = []
    path = SKILL_ROOT / "templates" / "求解" / "冻结数字.json"
    if path.is_file():
        try:
            data = json.loads(read_text(path))
        except json.JSONDecodeError:
            data = {}
        for key, val in data.items():
            if key.startswith("$"):
                continue
            if isinstance(val, dict):
                val = val.get("value")
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                values.append(f"{float(val):g}")
    # 整数或过短的数字（如 1.6）太容易撞上真实值，不列为示例
    values = [v for v in values if "." in v and len(v.replace(".", "")) >= 3]
    return values or FALLBACK_SAMPLE_NUMBERS


def sample_hits(text: str, token: str) -> int:
    """按数字边界匹配示例值：17.8 不命中 117.8 / 17.85 / 0.178。"""
    pattern = r"(?<![\d.])" + re.escape(token) + r"(?![\d.])"
    return len(re.findall(pattern, text))


def read_text(path: Path) -> str:
    """读文本：BOM/UTF-8/GB18030/GBK 依次尝试，统一 CRLF/CR → LF。

    行尾不归一化会让 `$` 锚点、逐行比较、哈希在不同机器上分叉（Windows
    core.autocrlf=true 时磁盘是 CRLF）。
    """
    text = None
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            text = path.read_text(encoding=enc)
            break
        except (UnicodeDecodeError, LookupError):
            continue
    if text is None:
        text = path.read_text(encoding="utf-8", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    text = read_text(path)
    if not text.strip():
        return []
    try:
        return list(csv.DictReader(io.StringIO(text)))
    except csv.Error:
        return []


def rel(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def load_cfg(skill_root: Path) -> tuple[dict, list[str]]:
    """读 thresholds.json；文件坏了要出声，不能静默用默认值。

    返回 (cfg, warnings)。坏文件/顶层非对象/关键节缺失都进 warnings，
    由 main 打到 stderr 并写进 JSON 报告，避免"阈值改了但门禁还按旧数判"。
    """
    warnings: list[str] = []
    cfg_path = skill_root / "values" / "thresholds.json"
    if not cfg_path.is_file():
        warnings.append(f"阈值文件不存在，已用内置默认值: {cfg_path}")
        return DEFAULT_CFG, warnings
    try:
        data = json.loads(read_text(cfg_path))
    except json.JSONDecodeError as exc:
        warnings.append(f"阈值文件 JSON 损坏（{exc}），已用内置默认值；请修复后重跑")
        return DEFAULT_CFG, warnings
    if not isinstance(data, dict):
        warnings.append("阈值文件顶层不是对象，已用内置默认值")
        return DEFAULT_CFG, warnings
    merged = {}
    for key, val in DEFAULT_CFG.items():
        merged[key] = dict(val)
        if isinstance(data.get(key), dict):
            merged[key].update(data[key])
        elif key in data:
            warnings.append(f"阈值节 {key} 不是对象，已忽略")
        elif key not in ("$comment", "version"):
            warnings.append(f"阈值缺节 {key}，已用内置默认值")
    return merged, warnings


class Report:
    def __init__(self) -> None:
        self.items: list[dict] = []
        self.dep_missing = False

    def add(self, check: str, level: str, message: str, path: str = "") -> None:
        self.items.append({"check": check, "level": level, "message": message, "path": path})

    def fails(self) -> list[dict]:
        return [i for i in self.items if i["level"] == "FAIL"]

    def warns(self) -> list[dict]:
        return [i for i in self.items if i["level"] == "WARN"]


def project_files(root: Path, pattern: str) -> list[Path]:
    out = []
    for p in root.glob(pattern):
        if not p.is_file() or any(part in ALWAYS_SKIP for part in p.parts):
            continue
        # scripts/templates/模型库/values 只在 root 顶层跳过；
        # 求解/问题1/scripts/ 这类项目子目录不跳过
        try:
            rel_parts = p.relative_to(root).parts
        except ValueError:
            rel_parts = ()
        if len(rel_parts) >= 2 and rel_parts[0] in ROOT_SKIP:
            continue
        out.append(p)
    return sorted(out)


def nonempty_rows(path: Path) -> int:
    """CSV 去表头后的非空数据行数（DictReader 读不到时退回按行数-1）。"""
    rows = read_csv_rows(path)
    if rows:
        return len([r for r in rows if any((v or "").strip() for v in r.values())])
    lines = [ln for ln in read_text(path).splitlines() if ln.strip()]
    return max(0, len(lines) - 1)


def numeric_tokens(text: str) -> list[float]:
    """抽取数字：先消掉千分位（1,085 / 1\\,085 / 1{,}085），再匹配含科学计数法的数。"""
    text = re.sub(r"(?<=\d)\{,\}(?=\d{3})", "", text)
    text = re.sub(r"(?<=\d)\\,\s*(?=\d{3})", "", text)
    text = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", text)
    return [float(t) for t in re.findall(r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", text)]


def header_keys(row: dict[str, str]) -> list[str]:
    return [k.strip() for k in row.keys() if k]


def pick_col(header: list[str], needle: str) -> str | None:
    for key in header:
        if needle in key:
            return key
    return None


# ---------------------------------------------------------------- checks
def check_artifacts(root: Path, phase: str, allow_missing: list[str], rep: Report) -> None:
    def need_any(patterns: list[str], label: str, check: str = "artifacts") -> None:
        hits = sorted({p for pat in patterns for p in project_files(root, pat)})
        if hits:
            rep.add(check, "PASS", f"{label}: {len(hits)} file(s), e.g. {rel(hits[0], root)}")
        else:
            rep.add(check, "FAIL", f"missing required artifact: {label} ({' / '.join(patterns)})")

    need_any(["求解/模型推导/框架设计.md"], "phase0 framework")
    fw = root / "求解" / "模型推导" / "框架设计.md"
    if fw.is_file():
        fw_text = read_text(fw)
        if not re.search(r"真题|历年|20\d{2}", fw_text):
            rep.add("artifacts", "WARN",
                    "框架设计缺『真题参照』：写明同类年份/题号与复用模块（工程主线必写）",
                    rel(fw, root))
        # SKILL §3 Phase 0：题型、核心量、N 问递进表、命题树四项缺一不可
        for label, pattern in (("题型", r"题型\s*[:：]\s*B[1-4]"),
                               ("核心量", r"核心量"),
                               ("N 问递进表", r"递进"),
                               ("命题树", r"命题树")):
            if not re.search(pattern, fw_text):
                rep.add("artifacts", "FAIL", f"框架设计缺『{label}』（Phase 0 五项之一）", rel(fw, root))
        blanks = len(re.findall(r"_{3,}", fw_text))
        if blanks >= 5:
            rep.add("artifacts", "WARN", f"框架设计仍有 {blanks} 处空白未填", rel(fw, root))
    if PHASES[phase] >= PHASES["solve"]:
        need_any(["求解/模型推导/问题*_数学推导.md"], "per-problem derivation")
        for d in project_files(root, "求解/模型推导/问题*_数学推导.md"):
            d_text = read_text(d)
            lack = [k for k in ("量纲", "假设", "方法") if k not in d_text]
            if lack:
                rep.add("artifacts", "WARN", "推导缺块: " + "、".join(lack), rel(d, root))
        need_any(["求解/符号与单位表.md"], "symbol & unit table")
        kind = detect_type(root)
        figure_pats = ["求解/问题*/图片/*.png", "求解/问题*/图片/**/*.png"]
        if kind.startswith("B4"):
            figure_pats.append("求解/图片/*.png")      # B4 的 EDA 图按契约放 求解/图片/
            need_any(["求解/数据核检.md"], "data checklist")
        else:
            need_any(["求解/参数来源表.csv"], "parameter source table")
        if "+B4" in kind and not (root / "求解" / "数据核检.md").is_file():
            rep.add("artifacts", "WARN",
                    "混合题附数据表，建议补 求解/数据核检.md（样本期/缺失/异常/泄漏）")
        need_any(["求解/冻结数字.json"], "frozen numbers")
        need_any(["求解/问题*/问题*_求解.py", "求解/问题*/*_求解.py"], "solver script")
        # 每个 问题X/ 目录都要有自己的求解脚本，不能只交一问（C 题 coding 假通过同类）
        for pdir in sorted((root / "求解").glob("问题*")):
            if not pdir.is_dir():
                continue
            pys = sorted(p for p in pdir.rglob("*.py") if p.is_file())
            if not pys:
                rep.add("artifacts", "FAIL",
                        f"{rel(pdir, root)} 缺求解脚本（每个问题一份 .py；同一脚本覆盖多问就放在问题1/）")
        for py in project_files(root, "求解/**/*.py"):
            try:
                py_compile.compile(str(py), doraise=True)
            except py_compile.PyCompileError as exc:
                rep.add("artifacts", "FAIL", f"py_compile 失败: {exc.msg.splitlines()[0][:120]}", rel(py, root))
        for extra, why in (("求解/运行说明.md", "环境/依赖/运行命令/随机种子"),
                           ("求解/requirements.txt", "第三方依赖清单（无依赖写注释即可）")):
            if not (root / extra).is_file():
                rep.add("artifacts", "WARN", f"{extra} missing（{why}）")
        result_csvs = sorted({p for pat in ("求解/问题*/结果/*.csv", "求解/问题*/结果/**/*.csv", "求解/结果/*.csv")
                              for p in project_files(root, pat)})
        if result_csvs:
            if all(nonempty_rows(p) == 0 for p in result_csvs):
                rep.add("artifacts", "FAIL", f"结果 CSV 全部只有表头/为空: {rel(result_csvs[0], root)}")
            else:
                rep.add("artifacts", "PASS", f"result CSV: {len(result_csvs)} file(s), e.g. {rel(result_csvs[0], root)}")
        else:
            rep.add("artifacts", "FAIL", "missing required artifact: result CSV (求解/问题*/结果/*.csv)")
        need_any(figure_pats, "result figure")
        if not project_files(root, "求解/进度.md"):
            rep.add("artifacts", "WARN", "求解/进度.md missing (not scored, but loses traceability)")
    if PHASES[phase] >= PHASES["paper"]:
        need_any(["论文/*.tex"], "paper .tex")
        if "compile" in allow_missing:
            rep.add("artifacts", "WARN", "compile exempted by --allow-missing compile")
        else:
            need_any(["论文/*.pdf"], "paper .pdf")
            need_any(["论文/*.log"], "compile log")
    if PHASES[phase] >= PHASES["review"]:
        seats = project_files(root, "审稿/seat-*.json")
        if len(seats) >= 3:
            rep.add("artifacts", "PASS", f"review scorecards: {len(seats)}")
        else:
            rep.add("artifacts", "FAIL", f"need 3 seat scorecards, found {len(seats)}")
        need_any(["审稿/修复记录.md", "审稿/*修复*.md"], "fix log")


def load_frozen(root: Path) -> dict[str, float]:
    path = root / "求解" / "冻结数字.json"
    if not path.is_file():
        return {}
    try:
        data = json.loads(read_text(path))
    except json.JSONDecodeError:
        return {}
    out = {}
    for k, v in data.items():
        if k.startswith("$"):
            continue
        if isinstance(v, dict) and "value" in v:
            try:
                out[k] = float(v["value"])
            except (TypeError, ValueError):
                continue
        elif isinstance(v, (int, float)):
            out[k] = float(v)
    return out


def strip_tex_comments(text: str) -> str:
    """逐行去掉未转义 % 之后的内容；保留行结构（行号不变）。"""
    return "\n".join(strip_tex_comment(ln) for ln in text.splitlines())


_INPUT_RE = re.compile(r"\\(?:input|include)\s*\{([^}]+)\}")


def collect_paper_tex(paper_dir: Path) -> list[Path]:
    """从主文件沿 \\input/\\include 递归收集论文 tex；找不到主文件才退回全部 .tex。

    只扫全部 .tex 会把备份稿/旧版草稿里的数字也算进"论文里出现过"，
    让 check_numbers 假通过；递归收集才是真正编译进 PDF 的文件集。
    """
    if not paper_dir.is_dir():
        return []
    main = None
    for name in ("论文.tex", "main.tex", "paper.tex"):
        candidate = paper_dir / name
        if candidate.is_file():
            main = candidate
            break
    if main is None:
        tops = sorted(paper_dir.glob("*.tex"))
        if len(tops) == 1:
            main = tops[0]
    if main is None:
        return sorted(paper_dir.rglob("*.tex"))

    seen: set[Path] = set()
    out: list[Path] = []

    def visit(path: Path) -> None:
        try:
            path = path.resolve()
        except OSError:
            return
        if path in seen or not path.is_file() or path.suffix.lower() != ".tex":
            return
        seen.add(path)
        out.append(path)
        for match in _INPUT_RE.finditer(read_text(path)):
            raw = match.group(1).strip()
            # 不能用 with_suffix：`5.1.问题1建模` 会把 `.问题1建模` 当后缀，变成 `5.1.问题1.tex`
            child = path.parent / (raw if raw.lower().endswith(".tex") else raw + ".tex")
            visit(child)

    visit(main)
    return out or sorted(paper_dir.rglob("*.tex"))


def strip_tex_comment(line: str) -> str:
    """去掉未转义 % 之后的内容（\\% 是正文百分号）。"""
    idx = 0
    while True:
        idx = line.find("%", idx)
        if idx < 0:
            return line
        backslashes, cur = 0, idx - 1
        while cur >= 0 and line[cur] == "\\":
            backslashes += 1
            cur -= 1
        if backslashes % 2 == 0:
            return line[:idx]
        idx += 1


def check_placeholders(root: Path, rep: Report, phase: str = "paper") -> None:
    frozen_vals = {round(float(v), 6) for v in load_frozen(root).values()}
    samples = load_sample_numbers()
    found = 0
    for p in project_files(root, "**/*"):
        if p.suffix.lower() not in TEXT_SUFFIX:
            continue
        text = read_text(p)
        is_tex = p.suffix.lower() == ".tex"
        # .tex 的 % 注释不会进 PDF：模板头部的 "\ph{...} 占位符必须替换" 说明不应误报
        visible = "\n".join(strip_tex_comment(ln) for ln in text.splitlines()) if is_tex else text
        for pat, label, always_fail, skip_comments in PLACEHOLDER_PATTERNS:
            source = visible if skip_comments else text
            for m in re.finditer(pat, source, flags=re.MULTILINE):
                found += 1
                # TODO/待定类标记在 frame 阶段只是草稿痕迹，告警即可；solve 起才阻断
                level = "FAIL" if (always_fail or PHASES[phase] >= PHASES["solve"]) else "WARN"
                rep.add("placeholders", level,
                        f"{label} at line {source[:m.start()].count(chr(10)) + 1}", rel(p, root))
        for token in samples:
            hits = sample_hits(text, token)
            if hits and round(float(token), 6) not in frozen_vals:
                found += hits
                level = "WARN" if p.suffix.lower() in DATA_SUFFIX else "FAIL"
                rep.add("placeholders", level,
                        f"template sample number {token} x{hits} still present "
                        f"(not in 冻结数字.json; 若是真实值请写入冻结数字)",
                        rel(p, root))
    if found == 0:
        rep.add("placeholders", "PASS", "no placeholder or sample number left")


# 摘要里这些命令的数字参数不是内容数字（\vspace{1em}、\input{0.摘要.tex} 等）
_SUMMARY_NOISE = re.compile(
    r"\\(?:vspace|hspace|setlength|addtolength|includegraphics|input|include"
    r"|label|ref|eqref|pageref|cite|bibliography|bibliographystyle)\*?"
    r"(?:\[[^\]]*\])?\{[^}]*\}"
)


def check_numbers(root: Path, rep: Report, allow_missing: list[str], cfg: dict) -> None:
    if "numbers" in allow_missing:
        rep.add("numbers", "WARN", "numbers check exempted by --allow-missing numbers")
        return
    frozen = load_frozen(root)
    if not frozen:
        rep.add("numbers", "FAIL", "求解/冻结数字.json missing or empty")
        return
    paper_dir = root / "论文"
    tex_files = collect_paper_tex(paper_dir)
    if not tex_files:
        rep.add("numbers", "FAIL", "no .tex under 论文/ to compare numbers")
        return
    # 注释里的数字不算"论文里出现过"；只统计真正编译进 PDF 的文件
    corpus = "\n".join(strip_tex_comments(read_text(p)) for p in tex_files)
    summary_parts: list[str] = []
    m = re.search(r"\\section\*?\{(?:Summary|Abstract|摘要)\}(.*?)(?:\\section|\\newpage)",
                  corpus, flags=re.S | re.I)
    if not m:
        m = re.search(r"\\begin\{(?:abstract|summary)\}(.*?)\\end\{(?:abstract|summary)\}",
                      corpus, flags=re.S | re.I)
    if m:
        summary_parts.append(m.group(1))
    # 单独成文件的摘要（\input{0.摘要.tex} / abstract.tex）也纳入摘要口径
    for p in tex_files:
        if re.search("摘要|abstract|summary", p.stem, re.I):
            summary_parts.append(strip_tex_comments(read_text(p)))
    summary = "\n".join(summary_parts) if summary_parts else corpus
    summary = _SUMMARY_NOISE.sub(" ", summary)
    tokens = numeric_tokens(corpus)
    summary_tokens = numeric_tokens(summary)
    near_tol = float(cfg.get("numbers", {}).get("nearTolerance", 0.01))
    max_missing = int(cfg.get("numbers", {}).get("maxMismatch", 0))
    missing, near = [], []
    for key, val in frozen.items():
        if val == 0:
            ok = any(abs(t) < 1e-9 for t in tokens)
        else:
            ok = any(abs(t - val) <= max(abs(val) * 1e-4, 1e-6) for t in tokens)
        if not ok:
            missing.append(f"{key}={val:g}")
    for t in summary_tokens:
        if "." not in str(t) or abs(t) < 0.05:
            continue
        for key, val in frozen.items():
            if val == 0 or abs(t - val) < 1e-9:
                continue
            if 0 < abs(t - val) / abs(val) <= near_tol:
                near.append(f"summary {t:g} vs frozen {key}={val:g}")
    if len(missing) > max_missing:
        rep.add("numbers", "FAIL", "values missing from paper: " + "; ".join(missing[:8]))
    else:
        rep.add("numbers", "PASS", f"{len(frozen)} frozen values all found in paper")
    if near:
        rep.add("numbers", "WARN", "near-but-unequal numbers (possible edit): " + "; ".join(near[:8]))


def check_figures(root: Path, rep: Report, allow_missing: list[str], cfg: dict) -> None:
    if "figures" in allow_missing:
        rep.add("figures", "WARN", "figure DPI check exempted by --allow-missing figures")
        return
    try:
        from PIL import Image
    except ImportError:
        rep.dep_missing = True
        rep.add("figures", "SKIP", "Pillow not installed; figure DPI unverified")
        return
    min_dpi = cfg["figures"].get("minDpi", 300)
    min_w = cfg["figures"].get("minWidthPx", 900)
    figs = sorted({p for pat in ("求解/**/图片/*.png", "论文/**/*.png")
                   for p in project_files(root, pat)})
    if not figs:
        rep.add("figures", "FAIL", "no PNG figure found")
        return
    bad_dpi, narrow = [], []
    for p in figs:
        try:
            with Image.open(p) as im:
                w, h = im.size
                dpi_info = im.info.get("dpi")
                dpi = float(dpi_info[0]) if isinstance(dpi_info, (tuple, list)) else float(dpi_info or 0)
        except Exception as exc:  # noqa: BLE001
            rep.add("figures", "FAIL", f"cannot open figure: {exc}", rel(p, root))
            continue
        if w < min_w:
            narrow.append(f"{rel(p, root)} ({w}px)")
        # 口径：DPI 元数据 >= 300（留 1% 浮点容差）直接通过；
        # 否则像素宽度 >= 2*minWidthPx 视为足够 300 dpi 印刷；
        # 无 DPI 元数据时按 minWidthPx 折算（与 thresholds.json 的 note 一致）。
        if dpi and dpi < min_dpi * 0.99 and w < int(min_w * 2):
            bad_dpi.append(f"{rel(p, root)} (dpi={dpi or 'none'}, w={w})")
    if narrow:
        rep.add("figures", "WARN", f"narrow figures (<{min_w}px): " + "; ".join(narrow[:5]))
    if bad_dpi:
        rep.add("figures", "FAIL", f"figures below {min_dpi} dpi / {int(min_w * 2)} px: " + "; ".join(bad_dpi[:5]))
    else:
        rep.add("figures", "PASS", f"{len(figs)} figures meet DPI rule" + (" (some narrow)" if narrow else ""))
    # 图表配额只数论文目录里的图表（求解/图片 是过程图，不占正文配额）
    paper_figs = project_files(root, "论文/**/*.png")
    limit = cfg["figures"].get("maxFigures", 12)
    if paper_figs and len(paper_figs) > limit:
        rep.add("figures", "WARN", f"论文目录 {len(paper_figs)} 张图 > 配额 {limit} 张（多余挪附录）")
    table_limit = cfg["figures"].get("maxTables", 10)
    tex_corpus = "\n".join(strip_tex_comments(read_text(p)) for p in collect_paper_tex(root / "论文"))
    table_count = len(re.findall(r"\\begin\{(?:table\*?|longtable)\}", tex_corpus))
    if table_count > table_limit:
        rep.add("figures", "WARN", f"论文 {table_count} 张表 > 配额 {table_limit} 张（原始数据表挪附录）")
    # 页数：从最新 .log 的 "Output written on x.pdf (N pages" 读取
    logs = sorted(project_files(root, "论文/*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    if logs:
        m = re.search(r"Output written on .*?\((\d+) pages?", read_text(logs[0]))
        page_limit = cfg["figures"].get("maxPages", 25)
        if m and int(m.group(1)) > page_limit:
            rep.add("figures", "WARN", f"论文 {m.group(1)} 页 > 正文预算 {page_limit} 页")


def check_latex(root: Path, rep: Report, allow_missing: list[str], cfg: dict) -> None:
    if "compile" in allow_missing:
        rep.add("latex", "WARN", "LaTeX log check exempted by --allow-missing compile")
        return
    logs = sorted(project_files(root, "论文/*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not logs:
        rep.add("latex", "FAIL", "no compile log under 论文/ (compile first: xelatex 论文.tex twice)")
        return
    text = read_text(logs[0])
    max_errors = int(cfg.get("compile", {}).get("maxErrorLines", 0))
    errors = [ln for ln in text.splitlines() if ln.startswith("!")]
    undefined = re.findall(r"(Reference|Citation).*?undefined", text)
    overfull = len(re.findall(r"Overfull \\hbox", text))
    if len(errors) > max_errors:
        rep.add("latex", "FAIL", f"{len(errors)} error line(s) starting with '!': {errors[0][:100]}")
    else:
        rep.add("latex", "PASS", f"{len(errors)} error line(s) starting with '!' (limit {max_errors})")
    # 第一遍编译不会有交叉引用；缺 .aux 说明只跑了一遍
    aux = project_files(root, "论文/*.aux")
    if not aux:
        rep.add("latex", "WARN", "no .aux under 论文/: xelatex 需连跑 2 遍补齐交叉引用")
    if undefined:
        rep.add("latex", "FAIL", f"{len(undefined)} undefined reference/citation")
    if overfull > 10:
        rep.add("latex", "WARN", f"{overfull} overfull hboxes; check column widths")


def check_units(root: Path, rep: Report, allow_missing: list[str], cfg: dict) -> None:
    if "units" in allow_missing:
        rep.add("units", "WARN", "units check exempted")
        return
    path = root / "求解" / "符号与单位表.md"
    if not path.is_file():
        rep.add("units", "FAIL", "求解/符号与单位表.md missing")
        return
    lines = [ln for ln in read_text(path).splitlines() if ln.strip().startswith("|")]
    header = lines[0] if lines else ""
    rows = [ln for ln in lines if not re.fullmatch(r"\|[-:\s|]+\|", ln.strip())]
    data_rows = rows[1:] if rows else []
    if not ("单位" in header or "量纲" in header):
        rep.add("units", "FAIL", "symbol table header lacks 单位/量纲 column")
        return
    need = cfg["units"].get("minSymbolRows", 8)
    if len(data_rows) < need:
        rep.add("units", "FAIL", f"symbol table has {len(data_rows)} rows, need >= {need}")
    else:
        rep.add("units", "PASS", f"symbol table rows: {len(data_rows)}")


def detect_type(root: Path) -> str:
    path = root / "求解" / "模型推导" / "框架设计.md"
    if not path.is_file():
        return ""
    m = re.search(r"题型\s*[:：]\s*(B[1-4](?:-[1-3])?(?:\s*\+\s*B[1-4](?:-[1-3])?)?)", read_text(path), re.I)
    return m.group(1).upper().replace(" ", "") if m else ""


def check_params(root: Path, rep: Report, cfg: dict) -> None:
    if detect_type(root).startswith("B4"):
        rep.add("params", "SKIP", "B4 数据题无参数来源表口径，改用数据核检（data 检查项）")
        return
    path = root / "求解" / "参数来源表.csv"
    if not path.is_file():
        rep.add("params", "FAIL", "求解/参数来源表.csv missing")
        return
    rows = read_csv_rows(path)
    if not rows:
        rep.add("params", "FAIL", "参数来源表.csv is empty or unparsable")
        return
    header = header_keys(rows[0])
    missing_cols = [c for c in cfg["params"]["requiredColumns"] if c not in header]
    if missing_cols:
        rep.add("params", "FAIL", "参数来源表 lacks columns: " + ", ".join(missing_cols))
        return
    src_col = pick_col(header, "来源类型")
    good = [r for r in rows if (r.get(src_col) or "").strip()]
    need = cfg["params"].get("minRows", 10)
    if len(good) < need:
        rep.add("params", "FAIL", f"参数来源表 has {len(good)} rows, need >= {need}")
    else:
        rep.add("params", "PASS", f"parameter rows: {len(good)}")
    allowed = set(cfg["params"].get("allowedSources", []))
    unknown, assumed = [], 0
    for r in good:
        s = (r.get(src_col) or "").strip()
        if s not in allowed:
            unknown.append(s or "<blank>")
        if "假设" in s:
            assumed += 1
    if unknown:
        rep.add("params", "WARN", "unknown 来源类型: " + ", ".join(sorted(set(unknown))[:5]))
    share = assumed / len(good) if good else 0.0
    limit = cfg["params"].get("maxAssumptionShare", 0.3)
    if share > limit + 1e-9:
        rep.add("params", "FAIL",
                f"『假设』类参数占比 {share:.0%} > {limit:.0%}；请补文献或补敏感性说明")
    else:
        rep.add("params", "PASS", f"『假设』类参数占比 {share:.0%} (limit {limit:.0%})")
    if not any("不确定度" in h for h in header):
        rep.add("params", "WARN", "参数来源表 lacks 不确定度 column")


def read_residuals(path: Path) -> list[float]:
    """只读『残差』列：带 % 视为百分数，<=0.05 视为小数形式（0.015=1.5%）。"""
    rows = read_csv_rows(path)
    if not rows:
        return []
    header = header_keys(rows[0])
    col = pick_col(header, "残差")
    if not col:
        return []
    vals = []
    for r in rows:
        cell = (r.get(col) or "").strip()
        m = re.search(r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", cell)
        if not m:
            continue
        v = float(m.group(0))
        if "%" in cell:
            vals.append(abs(v))
        elif abs(v) <= 0.05:
            vals.append(abs(v) * 100)  # 小数形式
        else:
            vals.append(abs(v))
    return vals


def check_engineering(root: Path, rep: Report, cfg: dict) -> None:
    eng = cfg["engineering"]
    kind = detect_type(root)
    is_phys = kind[:2] in ("B1", "B2", "B3")
    is_layout = kind[:2] == "B3" or "+B3" in kind

    # 1) 降级声明
    if is_phys:
        path = root / "求解" / "降级声明.md"
        if not path.is_file():
            rep.add("engineering", "FAIL", "求解/降级声明.md missing (B1–B3 必须声明是否使用仿真)")
        else:
            text = read_text(path)
            missing = [f for f in eng["degradationFields"] if f not in text]
            if missing:
                rep.add("engineering", "FAIL", "降级声明缺字段: " + ", ".join(missing), rel(path, root))
            else:
                rep.add("engineering", "PASS", "降级声明四字段齐全", rel(path, root))
    elif kind.startswith("B4"):
        rep.add("engineering", "SKIP", "B4 数据决策题不要求降级声明")
    else:
        rep.add("engineering", "WARN", f"题型未判定（框架设计.md 开头写 `题型: B1`，现读到的类型是『{kind or '空'}』），跳过降级/优化检查")

    # 2) 守恒校核 / 误差区间
    if is_phys:
        path = root / "求解" / "验证" / "守恒校核.csv"
        if not path.is_file():
            rep.add("engineering", "FAIL", "求解/验证/守恒校核.csv missing")
        else:
            text = read_text(path)
            first = text.splitlines()[0] if text.strip() else ""
            if "残差" not in first:
                rep.add("engineering", "FAIL", "守恒校核.csv 首行缺少『残差』列", rel(path, root))
            else:
                vals = read_residuals(path)
                limit_pct = eng.get("conservationMaxRelResidual", 0.02) * 100
                if not vals:
                    rep.add("engineering", "FAIL", "守恒校核.csv 没有可解析的残差数值", rel(path, root))
                elif max(vals) > limit_pct + 1e-9:
                    rep.add("engineering", "FAIL",
                            f"守恒残差最大 {max(vals):.2f}% > {limit_pct:.0f}%", rel(path, root))
                else:
                    rep.add("engineering", "PASS",
                            f"守恒残差最大 {max(vals):.2f}% <= {limit_pct:.0f}%", rel(path, root))
    elif kind.startswith("B4"):
        rep.add("engineering", "SKIP", "B4 数据题的误差/区间由 data 检查项负责")

    # 3) 初值与算法 / Pareto
    if is_phys:
        igu = root / "求解" / "优化" / "初值与算法.csv"
        if not igu.is_file():
            rep.add("engineering", "FAIL", "求解/优化/初值与算法.csv missing（初值≥3、算法≥2）")
        else:
            rows = read_csv_rows(igu)
            header = header_keys(rows[0]) if rows else []
            gcol = pick_col(header, "初值")
            acol = pick_col(header, "算法")
            if not gcol or not acol:
                rep.add("engineering", "FAIL", "初值与算法.csv 需含『初值』与『算法』列")
            else:
                guesses = {(r.get(gcol) or "").strip() for r in rows if (r.get(gcol) or "").strip()}
                algos = {(r.get(acol) or "").strip() for r in rows if (r.get(acol) or "").strip()}
                need_g = eng.get("minInitialGuesses", 3)
                need_a = eng.get("minAlgorithms", 2)
                if len(guesses) < need_g or len(algos) < need_a:
                    rep.add("engineering", "FAIL",
                            f"初值 {len(guesses)} 组 / 算法 {len(algos)} 种，要求 ≥{need_g} / ≥{need_a}")
                else:
                    rep.add("engineering", "PASS",
                            f"初值 {len(guesses)} 组、算法 {len(algos)} 种")

        pareto = root / "求解" / "优化" / "Pareto.csv"
        if not pareto.is_file():
            level = "FAIL" if is_layout else "WARN"
            rep.add("engineering", level, "求解/优化/Pareto.csv missing" +
                    ("（B3 布局题必须有 ≥5 点前沿）" if is_layout else "（单目标 B1/B2 可暂缺）"))
        else:
            rows = len([r for r in read_csv_rows(pareto) if any((v or "").strip() for v in r.values())])
            need = eng.get("minParetoPoints", 5)
            if rows < need:
                rep.add("engineering", "FAIL", f"Pareto 点 {rows} 个 < {need}", rel(pareto, root))
            else:
                rep.add("engineering", "PASS", f"Pareto 点 {rows} 个", rel(pareto, root))

    # 4) 网格/步长无关性（B2 必须有；B1/B3 做了 CFD 也应有）：相对变化 <= 2%
    if is_phys:
        gi = root / "求解" / "验证" / "网格无关性.csv"
        limit = float(cfg.get("verification", {}).get("gridIndependenceMaxRelChange", 0.02)) * 100
        if not gi.is_file():
            level = "WARN" if kind[:2] == "B2" else "PASS"
            rep.add("engineering", level,
                    "求解/验证/网格无关性.csv missing" + ("（B2 要求三档网格 GCI ≤2%）" if level == "WARN"
                                                           else "（B1/B3 未做 CFD 可不交）"))
        else:
            rows = read_csv_rows(gi)
            header = header_keys(rows[0]) if rows else []
            col = pick_col(header, "相对变化") or pick_col(header, "GCI")
            vals = []
            for r in rows:
                cell = (r.get(col) or "").strip() if col else ""
                mm = re.search(r"\d+(?:\.\d+)?", cell)
                if mm:
                    vals.append(float(mm.group(0)))
            if not vals:
                rep.add("engineering", "FAIL", "网格无关性.csv 缺『相对变化(%)』或『GCI(%)』数值列", rel(gi, root))
            elif max(vals) > limit + 1e-9:
                rep.add("engineering", "FAIL",
                        f"网格无关性相对变化最大 {max(vals):.2f}% > {limit:.0f}%", rel(gi, root))
            else:
                rep.add("engineering", "PASS", f"网格无关性相对变化最大 {max(vals):.2f}% <= {limit:.0f}%",
                        rel(gi, root))


def _validation_csv(root: Path, name: str) -> Path | None:
    """验证表按契约放 求解/验证/；兼容按问分目录的 求解/问题X/验证/。"""
    main = root / "求解" / "验证" / name
    if main.is_file():
        return main
    cands = sorted(project_files(root, f"求解/问题*/验证/{name}"))
    return cands[0] if cands else main


def check_data(root: Path, rep: Report, cfg: dict) -> None:
    """B4 数据题门禁：数据核检六项、回测折数、模型数与指标列、区间、EDA 图。"""
    dcfg = cfg.get("data", {})
    kind = detect_type(root)
    if "+B4" in kind:
        # 混合题：数据只做参数标定/验证，必须有"数据→参数"映射表
        mp = root / "求解" / "数据参数映射.csv"
        if not mp.is_file():
            rep.add("data", "FAIL", "B1+B4 混合题需要 求解/数据参数映射.csv（测点→参数→置信区间）")
        else:
            rows = [r for r in read_csv_rows(mp) if any((v or "").strip() for v in r.values())]
            if not rows:
                rep.add("data", "FAIL", "数据参数映射.csv 为空或不可解析", rel(mp, root))
            else:
                header = header_keys(rows[0])
                need_cols = ["测点", "参数", "标定方法", "置信区间"]
                missing = [c for c in need_cols
                           if not any(c in h for h in header)]
                if missing:
                    rep.add("data", "FAIL", "数据参数映射缺列: " + ", ".join(missing),
                            rel(mp, root))
                elif len(rows) < 2:
                    rep.add("data", "FAIL", "数据参数映射至少 2 行（至少标定 2 个参数）",
                            rel(mp, root))
                else:
                    rep.add("data", "PASS", f"数据→参数映射 {len(rows)} 行", rel(mp, root))
        cands = [p for p in project_files(root, "求解/验证/*.csv") + project_files(root, "求解/问题*/验证/*.csv")
                 if ("误差" in p.name or "区间" in p.name)]
        if not cands:
            rep.add("data", "WARN", "混合题建议补 求解/验证/误差与区间.csv（留出段验证误差）")
        if not (root / "求解" / "数据核检.md").is_file():
            rep.add("data", "WARN", "混合题建议补 求解/数据核检.md（样本期/缺失率/异常/泄漏检查）")
        return
    if not kind.startswith("B4"):
        rep.add("data", "SKIP", f"题型 {kind or '未判定'} 非纯 B4，跳过数据项")
        return

    # 1) 数据核检六项
    path = root / "求解" / "数据核检.md"
    if not path.is_file():
        rep.add("data", "FAIL", "求解/数据核检.md missing（B4 必须做数据核检）")
    else:
        text = read_text(path)
        need = dcfg.get("requiredChecklistItems", [])
        missing = [k for k in need if k not in text]
        if missing:
            rep.add("data", "FAIL", "数据核检缺项: " + ", ".join(missing), rel(path, root))
        else:
            rep.add("data", "PASS", "数据核检六项齐全", rel(path, root))
            blanks = text.count("____")
            if blanks >= 5:
                rep.add("data", "WARN", f"数据核检仍有 {blanks} 处空白未填", rel(path, root))
        # 训练段缺失率上限（只告警：缺失率高不一定错，但必须解释）
        share_limit = float(dcfg.get("maxTrainMissingShare", 0.3)) * 100
        for mm in re.finditer(r"缺失率[^\d\n]{0,12}(\d+(?:\.\d+)?)\s*%", text):
            if float(mm.group(1)) > share_limit + 1e-9:
                rep.add("data", "WARN",
                        f"数据核检缺失率 {mm.group(1)}% > {share_limit:.0f}%：说明插值/删除对结论的影响",
                        rel(path, root))
                break

    # 2) 滚动回测
    bt = _validation_csv(root, "回测.csv")
    if not bt.is_file():
        rep.add("data", "FAIL", "求解/验证/回测.csv missing（需 ≥3 折且按时间切分）")
    else:
        rows = [r for r in read_csv_rows(bt) if any((v or "").strip() for v in r.values())]
        if not rows:
            rep.add("data", "FAIL", "回测.csv 为空或不可解析", rel(bt, root))
        else:
            header = header_keys(rows[0])
            fcol = pick_col(header, "折")
            need = dcfg.get("minBacktestFolds", 3)
            if not fcol:
                # 没有折数列就无法证明 ≥3 折，不能按行数冒充
                rep.add("data", "FAIL", "回测.csv 缺『折』列（F1/F2/F3…），无法核验滚动折数", rel(bt, root))
            else:
                folds = len({(r.get(fcol) or "").strip() for r in rows if (r.get(fcol) or "").strip()})
                if folds < need:
                    rep.add("data", "FAIL", f"回测折数 {folds} < {need}", rel(bt, root))
                else:
                    rep.add("data", "PASS", f"回测折数 {folds}", rel(bt, root))
            body = read_text(bt)
            if not re.search("时间|日期|滚动|训练|测试|train|test|window|rolling", body, re.I):
                rep.add("data", "WARN", "回测表未见时间切分/滚动窗口标记，请确认不是随机划分",
                        rel(bt, root))

    # 3) 模型对比表
    mc = _validation_csv(root, "模型对比.csv")
    if not mc.is_file():
        rep.add("data", "FAIL", "求解/验证/模型对比.csv missing（需 ≥3 模型含基线）")
    else:
        rows = [r for r in read_csv_rows(mc) if any((v or "").strip() for v in r.values())]
        if not rows:
            rep.add("data", "FAIL", "模型对比.csv 为空或不可解析", rel(mc, root))
        else:
            header = header_keys(rows[0])
            metric_cols = [h for h in header if re.search(
                r"RMSE|MAE|MAPE|MASE|NSE|R2|R²|F1|Accuracy|AUC|Precision|Recall", h, re.I)]
            if len(metric_cols) < 2:
                rep.add("data", "FAIL",
                        "模型对比.csv 至少需要 2 个指标列（RMSE/MAE/MASE/F1/AUC 等）",
                        rel(mc, root))
            else:
                rep.add("data", "PASS", "指标列: " + ", ".join(metric_cols[:6]), rel(mc, root))
            mcol = pick_col(header, "模型") or pick_col(header, "方法")
            models = ({(r.get(mcol) or "").strip() for r in rows
                       if (r.get(mcol) or "").strip()} if mcol else set())
            need = dcfg.get("minModels", 3)
            if not mcol:
                rep.add("data", "FAIL", "模型对比.csv 缺『模型』列", rel(mc, root))
            elif len(models) < need:
                rep.add("data", "FAIL", f"对比模型 {len(models)} 个 < {need}（须含基线）",
                        rel(mc, root))
            else:
                rep.add("data", "PASS", f"对比模型 {len(models)} 个", rel(mc, root))
            names = " ".join(models).lower()
            if models and not re.search("基线|naive|benchmark|baseline|均值|季节|多数类", names):
                rep.add("data", "WARN", "模型对比缺少基线行（naive/季节 naive/均值/多数类）",
                        rel(mc, root))
            # 主模型至少不劣于 naive：误差类指标取 min，越大越好类取 max；只告警
            if mcol and models:
                verdict = _naive_verdict(rows, mcol, metric_cols, dcfg)
                if verdict:
                    rep.add("data", *verdict)

    # 4) 预测区间 / 覆盖率
    if dcfg.get("requireInterval", True):
        cands = [p for p in project_files(root, "求解/验证/*.csv") + project_files(root, "求解/问题*/验证/*.csv")
                 if ("误差" in p.name or "区间" in p.name)]
        ok = False
        for p in cands:
            body = read_text(p)
            first = body.splitlines()[0] if body.strip() else ""
            nrows = len([ln for ln in body.splitlines()[1:] if ln.strip()])
            if re.search("区间|覆盖率|CI|置信", first, re.I) and nrows >= 3:
                ok = True
                rep.add("data", "PASS", f"区间/误差表: {rel(p, root)} ({nrows} rows)", rel(p, root))
                break
        if not ok:
            rep.add("data", "FAIL",
                    "缺 求解/验证/误差与区间.csv（表头含『区间』或『覆盖率』且 ≥3 行）")

    # 5) EDA 图
    figs = {p for pat in ("求解/图片/*.png", "求解/**/图片/*.png")
            for p in project_files(root, pat)}
    need = dcfg.get("minEdaFigures", 3)
    if len(figs) < need:
        rep.add("data", "WARN", f"求解/图片 下只有 {len(figs)} 张 PNG，EDA 建议 ≥{need} 张")
    else:
        rep.add("data", "PASS", f"求解图片 {len(figs)} 张")


def _cell_float(raw: str) -> float | None:
    m = re.search(r"[+-]?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?", raw or "")
    return float(m.group(0)) if m else None


def _naive_verdict(rows: list[dict[str, str]], mcol: str, metric_cols: list[str],
                   dcfg: dict) -> tuple[str, str] | None:
    """模型对比表里，非基线模型的最佳主指标至少不劣于 naive（minNaiveImprovement=0）。

    返回 (level, message)；无法判定时返回 None（缺基线行已由上层告警）。
    """
    higher_better = re.compile(r"NSE|R2|R²|F1|Accuracy|AUC|Precision|Recall", re.I)
    baseline_rows = [r for r in rows if re.search(r"naive|基线|均值|季节|多数类|benchmark", (r.get(mcol) or ""), re.I)]
    model_rows = [r for r in rows if r not in baseline_rows]
    if not baseline_rows or not model_rows or not metric_cols:
        return None
    worse = []
    for col in metric_cols:
        base_vals = [v for v in (_cell_float(r.get(col)) for r in baseline_rows) if v is not None]
        model_vals = [v for v in (_cell_float(r.get(col)) for r in model_rows) if v is not None]
        if not base_vals or not model_vals:
            continue
        best_base = max(base_vals) if higher_better.search(col) else min(base_vals)
        best_model = max(model_vals) if higher_better.search(col) else min(model_vals)
        gain = (best_model - best_base) if higher_better.search(col) else (best_base - best_model)
        floor = float(dcfg.get("minNaiveImprovement", 0.0))
        if gain < floor - 1e-12:
            worse.append(f"{col}: 主模型 {best_model:g} 未优于基线 {best_base:g}")
    if worse:
        return ("WARN", "主模型未跑赢基线（精度不算数）: " + "; ".join(worse[:3]))
    return ("PASS", "主模型主指标均不劣于基线")


def check_perf(root: Path, rep: Report) -> None:
    # 结果/ 下的方案对比表，或 B4 的 验证/模型对比.csv，二者任一即可
    cands = [p for pat in ("求解/**/结果/*.csv", "求解/结果/*.csv", "求解/验证/模型对比.csv",
                           "求解/问题*/验证/模型对比.csv")
             for p in project_files(root, pat)]
    good = []
    for p in cands:
        text = read_text(p)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if not lines:
            continue
        first = lines[0].lower()
        if any(k in first for k in ("方案", "方法", "模型", "method", "scheme", "model")):
            rows = len(lines) - 1
            if rows >= 2:
                good.append((p, rows))
    if good:
        rep.add("perf", "PASS", f"方案对比表: {rel(good[0][0], root)} ({good[0][1]} rows)")
    else:
        rep.add("perf", "FAIL", "缺少方案/方法对比表（结果 CSV 表头含『方案』/『方法』/『模型』且 ≥2 行；B4 可用 求解/验证/模型对比.csv）")


def check_consistency(root: Path, rep: Report, cfg: dict) -> None:
    """跨位置一致性：绝对化措辞/区间算术/溯源哈希/引文/表格/claim 表。"""
    if _check_consistency is None:
        rep.add("consistency", "FAIL",
                "consistency.py 缺失或损坏，无法执行跨位置一致性检查"
                + (f": {_CONSISTENCY_IMPORT_ERROR}" if _CONSISTENCY_IMPORT_ERROR else ""))
        return
    paper_dir = root / "论文"
    if not paper_dir.is_dir():
        rep.add("consistency", "SKIP", "no 论文/ directory")
        return
    try:
        result = _check_consistency(paper_dir, cfg, root)
    except Exception as exc:  # noqa: BLE001 - 门禁要给出可读错误而不是崩栈
        rep.add("consistency", "FAIL", f"consistency crashed: {exc}")
        return
    status = str(result.get("status", "FAIL"))
    detail = str(result.get("detail", ""))
    if status == "N/A":
        rep.add("consistency", "SKIP", detail)
    elif status == "FAIL":
        rep.add("consistency", "FAIL", detail)
    else:
        rep.add("consistency", "PASS", detail)


def check_ai_taste(root: Path, rep: Report, cfg: dict) -> None:
    """文风体检：AI 套话/连接词/句式/段落均匀度（中英文自动选语言）。"""
    if _ai_taste is None:
        rep.add("aiTaste", "FAIL",
                "ai_taste.py 缺失或损坏，无法执行文风检查"
                + (f": {_AI_TASTE_IMPORT_ERROR}" if _AI_TASTE_IMPORT_ERROR else ""))
        return
    paper_dir = root / "论文"
    files = collect_paper_tex(paper_dir)
    if not files:
        rep.add("aiTaste", "SKIP", "no 论文/*.tex")
        return
    try:
        result = _ai_taste.analyze_files(files, cfg.get("aiTaste"))
    except Exception as exc:  # noqa: BLE001 - 门禁要给出可读错误而不是崩栈
        rep.add("aiTaste", "FAIL", f"ai_taste crashed: {exc}")
        return
    status = str(result.get("status", "FAIL"))
    detail = str(result.get("detail", ""))
    if status == "SKIP":
        rep.add("aiTaste", "SKIP", detail)
    elif status == "FAIL":
        issues = "；".join(result.get("issues", [])[:4]) or "无扣分明细"
        rep.add("aiTaste", "FAIL", f"{detail}；{issues}", rel(files[0], root))
    else:
        rep.add("aiTaste", "PASS", detail, rel(files[0], root))


def _to_float_or_none(raw) -> float | None:
    if isinstance(raw, bool):          # True/False 不是分数
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


def check_review(root: Path, rep: Report, cfg: dict) -> None:
    seats = project_files(root, "审稿/seat-*.json")
    floor = cfg["review"].get("floor", 70)
    award = cfg["review"].get("awardScore", 85)
    dim_floor = cfg["review"].get("awardDimensionFloor", 70)
    spread_lim = cfg["review"].get("spreadRecheck", 20)
    need_seats = int(cfg["review"].get("seats", 3))
    canon = cfg["review"].get("dimensions", REVIEW_DIMENSIONS)
    if not isinstance(canon, dict) or not canon:
        canon = REVIEW_DIMENSIONS
    if len(seats) < need_seats:
        rep.add("review", "FAIL", f"need {need_seats} seat scorecards, found {len(seats)}")
        return
    totals, signatures = [], []
    per_dim: dict[str, list[float]] = {}
    for p in seats[:need_seats]:
        seat = p.stem.replace("seat-", "")
        try:
            data = json.loads(read_text(p))
        except json.JSONDecodeError as exc:
            rep.add("review", "FAIL", f"invalid JSON: {exc}", rel(p, root))
            continue
        if not isinstance(data, dict):
            rep.add("review", "FAIL", "scorecard must be a JSON object", rel(p, root))
            continue
        if data.get("seat") not in (None, "") and str(data.get("seat")).lower() != seat.lower():
            rep.add("review", "FAIL", f"卡内 seat={data.get('seat')} 与文件名 seat-{seat}.json 不一致", rel(p, root))
            continue
        dims = data.get("dimensions")
        if not isinstance(dims, dict) or not dims:
            rep.add("review", "FAIL", "dimensions missing", rel(p, root))
            continue
        missing = [k for k in canon if k not in dims]
        extra = [k for k in dims if k not in canon]
        if missing or extra:
            rep.add("review", "FAIL",
                    "维度必须恰为 " + "/".join(canon) +
                    (f"；缺 {','.join(missing)}" if missing else "") +
                    (f"；多 {','.join(extra)}" if extra else ""), rel(p, root))
            continue
        wsum, total, bad = 0.0, 0.0, []
        scores: dict[str, float] = {}
        for name, d in dims.items():
            if not isinstance(d, dict):
                bad.append(f"{name}: not an object")
                continue
            w = _to_float_or_none(d.get("weight", 0))
            s = _to_float_or_none(d.get("score", -1))
            if w is None or s is None:
                bad.append(f"{name}: weight/score not numeric")
                continue
            if abs(w - float(canon[name])) > 0.01:
                bad.append(f"{name}: weight {w:.2f} != 契约 {float(canon[name]):.2f}")
            wsum += w
            total += s * w
            scores[name] = s
            per_dim.setdefault(str(name), []).append(s)
            if not 0 <= s <= 100:
                bad.append(f"{name}: score {s:g} out of 0-100")
            ev = d.get("evidence")
            if not isinstance(ev, str) or len(ev.strip()) < 4:
                bad.append(f"{name}: 缺证据（每维至少一条文件+位置+原文）")
            elif ev.strip().lower() in {"good", "bad", "ok", "无", "n/a"}:
                rep.add("review", "WARN", f"{name}: 证据只写了『{ev.strip()}』", rel(p, root))
        if bad:
            rep.add("review", "FAIL", "; ".join(bad), rel(p, root))
            continue
        if abs(wsum - 1.0) > 0.01:
            rep.add("review", "FAIL", f"weights sum to {wsum:.2f}, need 1.00", rel(p, root))
        blocking = data.get("blocking") or []
        if isinstance(blocking, list) and blocking:
            rep.add("review", "FAIL", f"seat {seat} 有科学错误 BLOCK: {str(blocking[0])[:80]}", rel(p, root))
        if str(data.get("verdict", "")).lower() == "fail":
            rep.add("review", "FAIL", f"seat {seat} verdict=fail", rel(p, root))
        reported = _to_float_or_none(data.get("weighted_total"))
        if reported is not None and abs(reported - total) > 0.5:
            rep.add("review", "FAIL",
                    f"seat {seat} 手填 weighted_total={reported:g} 与机器算的 {total:.1f} 不符",
                    rel(p, root))
        totals.append(total)
        signatures.append(tuple(sorted((k, round(v, 1)) for k, v in scores.items())))
        low = [f"{k}={v:g}" for k, v in scores.items() if v < dim_floor]
        if total < floor:
            rep.add("review", "FAIL", f"seat {seat} weighted total {total:.1f} < {floor}", rel(p, root))
        elif total >= award and low:
            rep.add("review", "WARN",
                    f"seat {seat} weighted total {total:.1f} 达 award 档，但单维 <{dim_floor}: "
                    + ", ".join(low) + "；该席按 pass 档并要求补证据", rel(p, root))
        elif total >= award:
            rep.add("review", "PASS", f"seat {seat} weighted total {total:.1f} (award band)", rel(p, root))
        else:
            rep.add("review", "PASS", f"seat {seat} weighted total {total:.1f} (pass band)", rel(p, root))
    # 同维席间极差 > 20 的维度需带证据重评（不取平均）
    wide = [f"{name} 极差 {max(vals) - min(vals):.0f}" for name, vals in per_dim.items()
            if len(vals) >= 2 and max(vals) - min(vals) > spread_lim]
    if wide:
        rep.add("review", "WARN", "同维席间差 > " + str(spread_lim) + ": " + "; ".join(wide[:5]) + "；对应维度补证据重评")
    # 三席分数逐维完全一致 → 独立性存疑（可能是复制粘贴，不是盲评）
    if len(signatures) >= 2 and len(set(signatures)) == 1:
        rep.add("review", "WARN", "三席逐维分数完全一致，独立性存疑：确认三份是独立盲评而不是复制")


# ---------------------------------------------------------------- main
def resolve_root(raw: str | Path) -> tuple[Path | None, str]:
    """按 求解/ 与 论文/ 标记定工作区；根下只有唯一带标记的子目录时自动下沉一层。"""
    root = Path(raw).resolve()
    if not root.is_dir():
        return None, f"root not found: {root}"
    if (root / "求解").is_dir() or (root / "论文").is_dir():
        return root, ""
    cands = [d for d in sorted(root.iterdir())
             if d.is_dir() and ((d / "求解").is_dir() or (d / "论文").is_dir())]
    if len(cands) == 1:
        return cands[0], f"auto-selected {cands[0].name}/（{root.name}/ 只放题面，产物在子目录）"
    hint = "；候选: " + ", ".join("--root " + c.name for c in cands[:5]) if cands else ""
    return None, f"{root} does not look like a project (no 求解/ or 论文/){hint}"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="APMCM B-problem deterministic gates")
    ap.add_argument("--root", default=".", help="project root (writable workspace)")
    ap.add_argument("--phase", default="paper", choices=list(PHASES))
    ap.add_argument("--json", nargs="?", const="-", default=None, help="write JSON report; no value = stdout")
    ap.add_argument("--allow-missing", nargs="*", default=[], choices=["compile", "numbers", "units", "figures"])
    ap.add_argument("--skip", nargs="*", default=[], choices=ALL_CHECKS, help="checks to skip")
    ap.add_argument("--soft", nargs="*", default=[], choices=ALL_CHECKS,
                    help="paper 阶段把指定检查的 FAIL 降为 WARN（仍打印证据，退出码不受影响）")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    if args.soft and args.phase != "paper":
        print("[ERROR] --soft 仅 paper 阶段支持（其他阶段请用 --skip）", file=sys.stderr)
        return 2

    root, root_note = resolve_root(args.root)
    if root is None:
        print(f"[ERROR] {root_note}", file=sys.stderr)
        return 2
    if root_note:
        print(f"[INFO] {root_note}", file=sys.stderr)

    cfg, cfg_warnings = load_cfg(Path(__file__).resolve().parent.parent)
    for msg in cfg_warnings:
        print(f"[WARN] {msg}", file=sys.stderr)
    rep = Report()
    phase = args.phase
    # (检查名, 起始阶段, 执行函数)：早于起始阶段只记 SKIP，避免 frame 阶段被后期产物误伤
    checks = [
        ("artifacts", "frame", lambda: check_artifacts(root, phase, args.allow_missing, rep)),
        ("placeholders", "frame", lambda: check_placeholders(root, rep, phase)),
        ("units", "solve", lambda: check_units(root, rep, args.allow_missing, cfg)),
        ("params", "solve", lambda: check_params(root, rep, cfg)),
        ("engineering", "solve", lambda: check_engineering(root, rep, cfg)),
        ("data", "solve", lambda: check_data(root, rep, cfg)),
        ("perf", "solve", lambda: check_perf(root, rep)),
        ("numbers", "paper", lambda: check_numbers(root, rep, args.allow_missing, cfg)),
        ("figures", "paper", lambda: check_figures(root, rep, args.allow_missing, cfg)),
        ("latex", "paper", lambda: check_latex(root, rep, args.allow_missing, cfg)),
        ("consistency", "paper", lambda: check_consistency(root, rep, cfg)),
        ("aiTaste", "paper", lambda: check_ai_taste(root, rep, cfg)),
        ("review", "review", lambda: check_review(root, rep, cfg)),
    ]
    for name, start, fn in checks:
        if name in args.skip:
            rep.add(name, "SKIP", "skipped by --skip")
        elif PHASES[phase] < PHASES[start]:
            rep.add(name, "SKIP", f"phase {phase} < {start}")
        else:
            fn()

    # --soft：只降级指定检查，证据仍打印；不改变"该检查确实跑了"的事实
    for soft in getattr(args, "soft", []):
        for item in rep.items:
            if item["check"] == soft and item["level"] == "FAIL":
                item["level"] = "WARN"
                item["message"] = "[soft] " + item["message"]

    report = {
        "root": str(root),
        "phase": phase,
        "type": detect_type(root),
        "summary": {"total": len(rep.items), "fail": len(rep.fails()), "warn": len(rep.warns())},
        "config_warnings": cfg_warnings,
        "soft": args.soft,
        "items": rep.items,
    }
    payload = json.dumps(report, ensure_ascii=False, indent=2)
    json_to_stdout = args.json == "-"
    if json_to_stdout:
        print(payload)
    elif args.json:
        Path(args.json).write_text(payload, encoding="utf-8")
        print(f"[OK] report -> {args.json}")

    if not args.quiet and not json_to_stdout:
        print(f"\nAPMCM-B verify | root={root} | phase={phase} | type={report['type'] or '?'}")
        for item in rep.items:
            path = f"  ({item['path']})" if item["path"] else ""
            print(f"[{item['level']}] {item['check']}: {item['message']}{path}")
        print(f"summary: {len(rep.items)} items, {len(rep.fails())} fail, {len(rep.warns())} warn")
        for msg in cfg_warnings:
            print(f"[WARN] {msg}")

    if rep.fails():
        return 1
    if rep.dep_missing:
        return 3
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
