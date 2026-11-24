#!/usr/bin/env python3
"""apmcm-b :: verify_b.py

APMCM B 题确定性门禁：产物齐全、占位残留、数字一致、图片 DPI、LaTeX 日志、
符号单位表、参数来源分级、工程项（降级声明/守恒残差/初值与算法/Pareto）、
方案对比表、三席评分卡。

用法：
  python verify_b.py --root . --phase paper
  python verify_b.py --root .. --phase review --json
  python verify_b.py --root . --phase solve --allow-missing units

退出码：0 全过 / 1 有阻断项 / 2 参数或工作区错误 / 3 缺依赖（结果未验证）
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import re
import sys
from pathlib import Path

try:
    from consistency import check_consistency as _check_consistency
except ImportError:  # 单文件运行且 consistency.py 缺失时仍能给出可读失败
    _check_consistency = None

PHASES = {"frame": 1, "solve": 2, "paper": 3, "review": 4}
ALL_CHECKS = ["artifacts", "placeholders", "numbers", "figures", "latex",
              "units", "params", "engineering", "perf", "data", "consistency", "review"]

TEXT_SUFFIX = {".md", ".tex", ".csv", ".json", ".py", ".txt"}
SKIP_DIRS = {".git", "__pycache__", "templates", "模型库", "scripts", "values", "node_modules"}

PLACEHOLDER_PATTERNS = [
    (r"\\ph\{", "unreplaced \\ph{...} macro"),
    (r"\bTODO\b|\bTBD\b|\bFIXME\b", "TODO/TBD/FIXME marker"),
    (r"待补|待填|待定|占位", "Chinese placeholder marker"),
    (r"lorem ipsum", "lorem ipsum sample text"),
]
# 模板里的演示数字（假值）：若仍出现且不在 冻结数字.json 中，判 FAIL
SAMPLE_NUMBERS = ["0.281", "17.8", "0.042", "79.5", "86.2"]

DEFAULT_CFG = {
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
    },
    "consistency": {
        "absoluteMaxPercent": 95,
        "arithmeticTolerancePct": 0.5,
        "arithmeticAbsFloor": 0.001,
        "quoteNumberThreshold": 3,
        "tableStampMinNumbers": 12,
    },
    "figures": {"minDpi": 300, "minWidthPx": 900, "maxFigures": 12},
    "review": {"awardScore": 85, "floor": 70, "spreadRecheck": 20, "seats": 3},
}


def read_text(path: Path) -> str:
    for enc in ("utf-8", "utf-8-sig", "gbk"):
        try:
            return path.read_text(encoding=enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return path.read_text(encoding="utf-8", errors="ignore")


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


def load_cfg(skill_root: Path) -> dict:
    cfg_path = skill_root / "values" / "thresholds.json"
    if cfg_path.is_file():
        try:
            data = json.loads(read_text(cfg_path))
        except json.JSONDecodeError:
            return DEFAULT_CFG
        merged = {}
        for key, val in DEFAULT_CFG.items():
            merged[key] = dict(val)
            if isinstance(data.get(key), dict):
                merged[key].update(data[key])
        return merged
    return DEFAULT_CFG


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
        if p.is_file() and not any(part in SKIP_DIRS for part in p.parts):
            out.append(p)
    return sorted(out)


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
    if fw.is_file() and not re.search(r"真题|历年|20\d{2}", read_text(fw)):
        rep.add("artifacts", "WARN",
                "框架设计缺『真题参照』：写明同类年份/题号与复用模块（工程主线必写）",
                rel(fw, root))
    if PHASES[phase] >= PHASES["solve"]:
        need_any(["求解/模型推导/问题*_数学推导.md"], "per-problem derivation")
        need_any(["求解/符号与单位表.md"], "symbol & unit table")
        if detect_type(root).startswith("B4"):
            need_any(["求解/数据核检.md"], "data checklist")
        else:
            need_any(["求解/参数来源表.csv"], "parameter source table")
        need_any(["求解/冻结数字.json"], "frozen numbers")
        need_any(["求解/问题*/问题*_求解.py", "求解/问题*/*_求解.py"], "solver script")
        need_any(["求解/问题*/结果/*.csv", "求解/问题*/结果/**/*.csv", "求解/结果/*.csv"], "result CSV")
        need_any(["求解/问题*/图片/*.png", "求解/问题*/图片/**/*.png", "求解/图片/*.png"], "result figure")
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


def check_placeholders(root: Path, rep: Report) -> None:
    frozen_vals = {round(float(v), 6) for v in load_frozen(root).values()}
    found = 0
    for p in project_files(root, "**/*"):
        if p.suffix.lower() not in TEXT_SUFFIX:
            continue
        text = read_text(p)
        for pat, label in PLACEHOLDER_PATTERNS:
            for m in re.finditer(pat, text, flags=re.MULTILINE):
                found += 1
                rep.add("placeholders", "FAIL",
                        f"{label} at line {text[:m.start()].count(chr(10)) + 1}", rel(p, root))
        for token in SAMPLE_NUMBERS:
            if token in text and round(float(token), 6) not in frozen_vals:
                found += 1
                rep.add("placeholders", "FAIL",
                        f"template sample number {token} still present (not in 冻结数字.json)",
                        rel(p, root))
    if found == 0:
        rep.add("placeholders", "PASS", "no placeholder or sample number left")


def check_numbers(root: Path, rep: Report, allow_missing: list[str]) -> None:
    if "numbers" in allow_missing:
        rep.add("numbers", "WARN", "numbers check exempted by --allow-missing numbers")
        return
    frozen = load_frozen(root)
    if not frozen:
        rep.add("numbers", "FAIL", "求解/冻结数字.json missing or empty")
        return
    tex_files = project_files(root, "论文/**/*.tex")
    if not tex_files:
        rep.add("numbers", "FAIL", "no .tex under 论文/ to compare numbers")
        return
    corpus = "\n".join(read_text(p) for p in tex_files)
    summary = corpus
    m = re.search(r"\\section\*\{Summary\}(.*?)(?:\\section|\\newpage)", corpus, flags=re.S | re.I)
    if not m:
        m = re.search(r"\\begin\{abstract\}(.*?)\\end\{abstract\}", corpus, flags=re.S | re.I)
    if m:
        summary = m.group(1)
    tokens = [float(t) for t in re.findall(r"[+-]?\d+(?:\.\d+)?", corpus)]
    summary_tokens = [float(t) for t in re.findall(r"[+-]?\d+(?:\.\d+)?", summary)]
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
            if 0 < abs(t - val) / abs(val) <= 0.01:
                near.append(f"summary {t:g} vs frozen {key}={val:g}")
    if missing:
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
    figs = [p for pat in ("求解/**/图片/*.png", "论文/**/*.png") for p in project_files(root, pat)]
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
        # PNG 的 pHYs 换算会给出 299.9994 这类浮点误差，留 1% 容差
        if float(dpi or 0) < min_dpi * 0.99 and w < int(min_w * 2):
            bad_dpi.append(f"{rel(p, root)} (dpi={dpi or 'none'}, w={w})")
    if narrow:
        rep.add("figures", "WARN", f"narrow figures (<{min_w}px): " + "; ".join(narrow[:5]))
    if bad_dpi:
        rep.add("figures", "FAIL", f"figures below {min_dpi} dpi / {int(min_w * 2)} px: " + "; ".join(bad_dpi[:5]))
    if not bad_dpi and not narrow:
        rep.add("figures", "PASS", f"{len(figs)} figures meet DPI/width rule")
    elif not bad_dpi:
        rep.add("figures", "PASS", f"{len(figs)} figures meet DPI rule (some narrow)")
    limit = cfg["figures"].get("maxFigures", 12)
    if len(figs) > limit:
        rep.add("figures", "WARN", f"{len(figs)} 张图 > 配额 {limit} 张（正文图 ≤12，多余挪附录）")


def check_latex(root: Path, rep: Report, allow_missing: list[str]) -> None:
    if "compile" in allow_missing:
        rep.add("latex", "WARN", "LaTeX log check exempted by --allow-missing compile")
        return
    logs = sorted(project_files(root, "论文/*.log"), key=lambda p: p.stat().st_mtime, reverse=True)
    if not logs:
        rep.add("latex", "FAIL", "no compile log under 论文/ (compile first: xelatex 论文.tex twice)")
        return
    text = read_text(logs[0])
    errors = [ln for ln in text.splitlines() if ln.startswith("!")]
    undefined = re.findall(r"(Reference|Citation).*?undefined", text)
    overfull = len(re.findall(r"Overfull \\hbox", text))
    if errors:
        rep.add("latex", "FAIL", f"{len(errors)} error line(s) starting with '!': {errors[0][:100]}")
    else:
        rep.add("latex", "PASS", "0 error line starting with '!'")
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
    m = re.search(r"题型\s*[:：]\s*(B[1-4](?:-[1-3])?(?:\s*\+\s*B[1-4](?:-[1-3])?)?)", read_text(path))
    return m.group(1) if m else ""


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
        m = re.search(r"[+-]?\d+(?:\.\d+)?", cell)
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
        rep.add("engineering", "WARN", "题型未判定（框架设计.md 第一行写 `题型: B1`），跳过降级/优化检查")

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
        cands = [p for p in project_files(root, "求解/验证/*.csv")
                 if ("误差" in p.name or "区间" in p.name)]
        if not cands:
            rep.add("data", "WARN", "混合题建议补 求解/验证/误差与区间.csv（留出段验证误差）")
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

    # 2) 滚动回测
    bt = root / "求解" / "验证" / "回测.csv"
    if not bt.is_file():
        rep.add("data", "FAIL", "求解/验证/回测.csv missing（需 ≥3 折且按时间切分）")
    else:
        rows = [r for r in read_csv_rows(bt) if any((v or "").strip() for v in r.values())]
        if not rows:
            rep.add("data", "FAIL", "回测.csv 为空或不可解析", rel(bt, root))
        else:
            header = header_keys(rows[0])
            fcol = pick_col(header, "折")
            folds = (len({(r.get(fcol) or "").strip() for r in rows
                          if (r.get(fcol) or "").strip()}) if fcol else len(rows))
            need = dcfg.get("minBacktestFolds", 3)
            if folds < need:
                rep.add("data", "FAIL", f"回测折数 {folds} < {need}", rel(bt, root))
            else:
                rep.add("data", "PASS", f"回测折数 {folds}", rel(bt, root))
            body = read_text(bt)
            if not re.search("时间|日期|滚动|训练|测试|train|test|window|rolling", body, re.I):
                rep.add("data", "WARN", "回测表未见时间切分/滚动窗口标记，请确认不是随机划分",
                        rel(bt, root))

    # 3) 模型对比表
    mc = root / "求解" / "验证" / "模型对比.csv"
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
            if models and len(models) < need:
                rep.add("data", "FAIL", f"对比模型 {len(models)} 个 < {need}（须含基线）",
                        rel(mc, root))
            elif models:
                rep.add("data", "PASS", f"对比模型 {len(models)} 个", rel(mc, root))
            names = " ".join(models).lower()
            if not re.search("基线|naive|benchmark|baseline|均值|季节", names):
                rep.add("data", "WARN", "模型对比缺少基线行（naive/季节 naive/均值/多数类）",
                        rel(mc, root))

    # 4) 预测区间 / 覆盖率
    cands = [p for p in project_files(root, "求解/验证/*.csv")
             if ("误差" in p.name or "区间" in p.name)]
    ok = False
    for p in cands:
        first = read_text(p).splitlines()[0] if read_text(p).strip() else ""
        nrows = len([ln for ln in read_text(p).splitlines()[1:] if ln.strip()])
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
        rep.add("data", "PASS", f"求解图片 {len(figs)} 张", )


def check_perf(root: Path, rep: Report) -> None:
    cands = [p for pat in ("求解/**/结果/*.csv", "求解/结果/*.csv") for p in project_files(root, pat)]
    good = []
    for p in cands:
        text = read_text(p)
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if not lines:
            continue
        first = lines[0].lower()
        if any(k in first for k in ("方案", "方法", "method", "scheme", "model")):
            rows = len(lines) - 1
            if rows >= 2:
                good.append((p, rows))
    if good:
        rep.add("perf", "PASS", f"方案对比表: {rel(good[0][0], root)} ({good[0][1]} rows)")
    else:
        rep.add("perf", "FAIL", "缺少方案/方法对比表（结果 CSV 表头含『方案』或『方法』且 ≥2 行）")


def check_consistency(root: Path, rep: Report, cfg: dict) -> None:
    """跨位置一致性：绝对化措辞/区间算术/溯源哈希/引文/表格/claim 表。"""
    if _check_consistency is None:
        rep.add("consistency", "FAIL", "consistency.py 缺失，无法执行跨位置一致性检查")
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


def check_review(root: Path, rep: Report, cfg: dict) -> None:
    seats = project_files(root, "审稿/seat-*.json")
    floor = cfg["review"].get("floor", 70)
    award = cfg["review"].get("awardScore", 85)
    spread_lim = cfg["review"].get("spreadRecheck", 20)
    if len(seats) < 3:
        rep.add("review", "FAIL", f"need 3 seat scorecards, found {len(seats)}")
        return
    totals = []
    for p in seats[:3]:
        try:
            data = json.loads(read_text(p))
        except json.JSONDecodeError as exc:
            rep.add("review", "FAIL", f"invalid JSON: {exc}", rel(p, root))
            continue
        dims = data.get("dimensions", {})
        if not dims:
            rep.add("review", "FAIL", "dimensions missing", rel(p, root))
            continue
        wsum = sum(float(d.get("weight", 0)) for d in dims.values())
        scores = [float(d.get("score", -1)) for d in dims.values()]
        if abs(wsum - 1.0) > 0.01:
            rep.add("review", "FAIL", f"weights sum to {wsum:.2f}, need 1.00", rel(p, root))
        if any(not 0 <= s <= 100 for s in scores):
            rep.add("review", "FAIL", "score out of 0-100", rel(p, root))
        total = sum(float(d.get("score", 0)) * float(d.get("weight", 0)) for d in dims.values())
        totals.append(total)
        if total < floor:
            rep.add("review", "FAIL", f"seat {data.get('seat', p.stem)} weighted total {total:.1f} < {floor}")
        elif total >= award:
            rep.add("review", "PASS", f"seat {data.get('seat', p.stem)} weighted total {total:.1f} (award band)")
        else:
            rep.add("review", "PASS", f"seat {data.get('seat', p.stem)} weighted total {total:.1f} (pass band)")
    if totals:
        spread = max(totals) - min(totals)
        if spread > spread_lim:
            rep.add("review", "WARN", f"seat spread {spread:.1f} > {spread_lim}; recheck dimensions with evidence")


# ---------------------------------------------------------------- main
def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="APMCM B-problem deterministic gates")
    ap.add_argument("--root", default=".", help="project root (writable workspace)")
    ap.add_argument("--phase", default="paper", choices=list(PHASES))
    ap.add_argument("--json", nargs="?", const="-", default=None, help="write JSON report; no value = stdout")
    ap.add_argument("--allow-missing", nargs="*", default=[], choices=["compile", "numbers", "units", "figures"])
    ap.add_argument("--skip", nargs="*", default=[], choices=ALL_CHECKS, help="checks to skip")
    ap.add_argument("--quiet", action="store_true")
    args = ap.parse_args(argv)

    root = Path(args.root).resolve()
    if not root.is_dir():
        print(f"[ERROR] root not found: {root}", file=sys.stderr)
        return 2
    if not (root / "求解").is_dir() and not (root / "论文").is_dir():
        print(f"[ERROR] {root} does not look like a project (no 求解/ or 论文/); "
              f"pass --root .. if products live one level up", file=sys.stderr)
        return 2

    cfg = load_cfg(Path(__file__).resolve().parent.parent)
    rep = Report()
    phase = args.phase
    # (检查名, 起始阶段, 执行函数)：早于起始阶段只记 SKIP，避免 frame 阶段被后期产物误伤
    checks = [
        ("artifacts", "frame", lambda: check_artifacts(root, phase, args.allow_missing, rep)),
        ("placeholders", "frame", lambda: check_placeholders(root, rep)),
        ("units", "solve", lambda: check_units(root, rep, args.allow_missing, cfg)),
        ("params", "solve", lambda: check_params(root, rep, cfg)),
        ("engineering", "solve", lambda: check_engineering(root, rep, cfg)),
        ("data", "solve", lambda: check_data(root, rep, cfg)),
        ("perf", "solve", lambda: check_perf(root, rep)),
        ("numbers", "paper", lambda: check_numbers(root, rep, args.allow_missing)),
        ("figures", "paper", lambda: check_figures(root, rep, args.allow_missing, cfg)),
        ("latex", "paper", lambda: check_latex(root, rep, args.allow_missing)),
        ("consistency", "paper", lambda: check_consistency(root, rep, cfg)),
        ("review", "review", lambda: check_review(root, rep, cfg)),
    ]
    for name, start, fn in checks:
        if name in args.skip:
            rep.add(name, "SKIP", "skipped by --skip")
        elif PHASES[phase] < PHASES[start]:
            rep.add(name, "SKIP", f"phase {phase} < {start}")
        else:
            fn()

    report = {
        "root": str(root),
        "phase": phase,
        "type": detect_type(root),
        "summary": {"total": len(rep.items), "fail": len(rep.fails()), "warn": len(rep.warns())},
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
        print(f"summary: {len(rep.items)} checks, {len(rep.fails())} fail, {len(rep.warns())} warn")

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
