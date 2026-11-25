"""跨位置一致性检查（B 题版）— 把"表/引文/措辞与最新产物不同步"变成可判定规则。

六个判据：
1. **绝对化措辞**：``full/fully/complete/100%/全部/完全/彻底`` 与 0<p<95 的
   百分数同句 → FAIL（"full electrification" 标在 50.07% 上就是这一类）；
   工程术语 ``fully developed`` / ``full load`` / ``完全混合`` / ``完全湍流`` /
   ``充分发展`` 不计，"不完全/未完全"也不算绝对化；
2. **区间算术**：``from A to B (C, P%)`` 必须满足 ``C≈A−B`` 且 ``P≈C/A``；
   旧数、手改单个端点都会在这里露出来；
3. **生成物溯源**：``% frozen-source: <path> sha256:<64hex>`` 的哈希必须与
   源文件当前内容一致——表/引文是旧副本时源文件已变、哈希不匹配；
4. **数字表格**：``table`` / ``table*`` / ``longtable`` 内含 ≥12 个数时必须
   写 ``frozen-source``（可带 sha256）或显式 ``manual``，否则 FAIL；
5. **手抄引文**：``quote`` 块里出现 ≥3 个"带千分位/小数"的数却没有
   ``frozen-source`` 声明 → FAIL（提醒改用 ``\\lstinputlisting`` 或补戳）；
6. **claim 映射表**：``claim映射表.csv`` / ``数字核对.csv`` /
   ``表18_信函数字核对.csv`` 等的"文中数字"必须与冻结键一致；``0.28``
   对 ``cd_opt=0.281`` 会直接报不符。"文中数字"一格只填一个数。

只读论文.tex（含分章 \\input 文件），不改任何文件；溯源戳只允许指向工作区内文件。
"""

from __future__ import annotations

import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

# ── 判据 1：绝对化措辞 ────────────────────────────────────────────────
# 只收用户口径里的词：full/fully/complete/100%/全部/完全/彻底。
# entire/全面 这类常用词不收，避免 "entire domain … 5%" 误杀。
_ABSOLUTE = re.compile(
    r"(?<![A-Za-z])(?:full|fully|complete|completely)(?![A-Za-z])"
    r"|100\s*(?:\\?%|\\percent\b)"
    r"|(?<!不)(?<!未)全部|(?<!不)(?<!未)完全|(?<!不)(?<!未)彻底",
    re.IGNORECASE,
)
# 工程术语/固定搭配里的 full / completely 不是"100% 的断言"
_ABSOLUTE_TECH = re.compile(
    r"fully\s+(?:developed|turbulent|mixed|coupled|implicit|explicit|compressible|incompressible)"
    r"|completely\s+mixed|complete\s+(?:combustion|mixing| dissolution)"
    r"|full[-\s](?:load|scale|speed|power|capacity|width|factorial|range|order|rank|film|well)"
    r"|完全混合|完全湍流|充分发展|完全燃烧|完全气体",
    re.IGNORECASE,
)
_PERCENT = re.compile(r"([0-9]+(?:\.[0-9]+)?)\s*(?:\\?%|\\percent\b)")

# ── 判据 2：区间算术 ──────────────────────────────────────────────────
_NUM = r"[+\-−]?[0-9][0-9,]*(?:\.[0-9]+)?"
_FROM_TO_EN = re.compile(
    rf"from\s+({_NUM})\s+(?:down\s+)?to\s+({_NUM})\s*[^\n(]{{0,40}}\(\s*({_NUM})\s*[^\n,)]{{0,25}},\s*({_NUM})\s*\\?%",
    re.IGNORECASE,
)
_FROM_TO_CN = re.compile(
    rf"从\s*({_NUM})\s*(?:降至|降到|减少到|下降至)\s*({_NUM})\s*[（(]\s*({_NUM})\s*[^，,)]{{0,25}}[，,]\s*({_NUM})\s*\\?%"
)

# ── 判据 3/4/5：溯源与表格/引文 ──────────────────────────────────────
# 路径允许含空格：吃到 " sha256:" 为止
_SOURCE_STAMP = re.compile(r"%\s*frozen-source:\s*(.+?)\s+sha256:([0-9a-fA-F]{64})")
_MANUAL_STAMP = re.compile(r"%\s*frozen-source:\s*manual\b", re.IGNORECASE)
_RICH_NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+|\d+\.\d+")
_CODE_BLOCK = re.compile(
    r"\\begin\{(?:lstlisting|minted|verbatim)\}.*?\\end\{(?:lstlisting|minted|verbatim)\}",
    re.DOTALL,
)
_QUOTE_BLOCK = re.compile(r"\\begin\{quote\}(.*?)\\end\{quote\}", re.DOTALL)
_TABLE_BLOCK = re.compile(
    r"\\begin\{(?:table\*?|longtable)\}(.*?)\\end\{(?:table\*?|longtable)\}",
    re.DOTALL,
)

# ── 判据 6：claim 映射表 ──────────────────────────────────────────────
_CLAIM_NUMBER = re.compile(r"[0-9]+(?:,[0-9]{3})*(?:\.[0-9]+)?")
_DEFAULT_CLAIM_NAMES = (
    "claim映射表.csv",
    "数字核对.csv",
    "表18_信函数字核对.csv",
    "letter_claims.csv",
    "claims.csv",
    "信中数字核对.csv",
)


def _read_text(path: Path) -> str:
    """BOM/UTF-8/GB18030/GBK 依次尝试，统一 CRLF/CR → LF（跨机器哈希与行号才一致）。"""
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


def _threshold(thresholds: dict[str, Any] | None, key: str, default: Any) -> Any:
    if isinstance(thresholds, dict):
        section = thresholds.get("consistency", {})
        if isinstance(section, dict) and key in section:
            return section[key]
    return default


def _strip_comment(line: str) -> str:
    """去掉未转义的 ``%`` 之后的内容（``\\%`` 是正文里的百分号）。"""
    index = 0
    while True:
        index = line.find("%", index)
        if index < 0:
            return line
        backslashes = 0
        cursor = index - 1
        while cursor >= 0 and line[cursor] == "\\":
            backslashes += 1
            cursor -= 1
        if backslashes % 2 == 0:
            return line[:index]
        index += 1


def _clean(text: str) -> str:
    """剥注释与代码块，保留行数（便于报行号）。"""
    text = _CODE_BLOCK.sub(lambda match: "\n" * match.group(0).count("\n"), text)
    return "\n".join(_strip_comment(line) for line in text.splitlines())


def _normalize(text: str) -> str:
    """千分位 ``\\,``、不断行空格 ``~``、数学定界符 ``$`` 换成普通字符（行数不变）。"""
    return text.replace("\\,", ",").replace("~", " ").replace("$", " ")


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _to_float(literal: str) -> float:
    return float(literal.replace(",", "").replace("\\,", "").replace(" ", "")
                 .replace("−", "-").replace("–", "-"))


_INPUT_RE = re.compile(r"\\(?:input|include)\s*\{([^}]+)\}")


def _iter_tex_files(paper_dir: Path) -> list[Path]:
    """从主文件沿 \\input/\\include 递归收集；找不到主文件才退回全部 .tex。

    只扫全部 .tex 会把备份稿/旧版草稿里的数字与表格也算进来，造成假冲突/假通过。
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
        for match in _INPUT_RE.finditer(_read_text(path)):
            raw = match.group(1).strip()
            child = path.parent / raw
            if child.suffix.lower() != ".tex":
                child = child.with_suffix(".tex")
            visit(child)

    visit(main)
    return out or sorted(paper_dir.rglob("*.tex"))


# 常见缩写后的点不切句（Fig. 3 / Eq. (1) / e.g. 5%），否则同句会被拆成两句漏判
_SENTENCE_END = re.compile(
    r"\b(?:Fig|Figs|Eq|Eqs|Ref|Refs|Tab|Sec|No|vs|cf|etc|al|e\.g|i\.e)\.\s*"  # 缩写，跳过
    r"|[。！？]|[.!?](?=\s+[A-Z0-9\\(])"
)


def _sentences(text: str):
    """按句号切句；缩写后的点、小数点后的点不算句末。"""
    start = 0
    for match in _SENTENCE_END.finditer(text):
        if re.match(r"[A-Za-z]", match.group(0)):   # 命中的是缩写，不是句末
            continue
        yield start, match.end()
        start = match.end()
    if start < len(text):
        yield start, len(text)


def _check_absolute(text: str, filename: str, maximum: float) -> list[str]:
    issues: list[str] = []
    for start, end in _sentences(text):
        sentence = text[start:end]
        tech_spans = [(m.start(), m.end()) for m in _ABSOLUTE_TECH.finditer(sentence)]
        word = None
        for candidate in _ABSOLUTE.finditer(sentence):
            if any(a <= candidate.start() < b for a, b in tech_spans):
                continue
            word = candidate
            break
        if word is None:
            continue
        for percent_match in _PERCENT.finditer(sentence):
            value = float(percent_match.group(1))
            if 0 < value < maximum:
                line = _line_of(text, start + word.start())
                issues.append(
                    f"{filename}:{line} 绝对化措辞「{word.group(0)}」与 {value:g}% 同句（<{maximum:g}%）"
                )
                break
    return issues


def _check_arithmetic(text: str, filename: str, tolerance: float,
                      abs_floor: float = 0.001) -> list[str]:
    issues: list[str] = []
    for pattern in (_FROM_TO_EN, _FROM_TO_CN):
        for match in pattern.finditer(text):
            begin, end, saved, percent = (abs(_to_float(item)) for item in match.groups())
            line = _line_of(text, match.start())
            delta = abs((begin - end) - saved)
            # 工程量常是 0.x 量级：绝对下限按 0.001 起，不能用 0.5
            allowed = max(abs_floor, abs(saved) * tolerance / 100.0)
            if delta > allowed:
                issues.append(
                    f"{filename}:{line} 区间算术不符: {begin:g} → {end:g} 之差应为 {begin - end:g}，文中写 {saved:g}"
                )
                continue
            if begin:
                expected = saved / begin * 100.0
                if abs(expected - percent) > tolerance:
                    issues.append(
                        f"{filename}:{line} 降幅不符: {saved:g}/{begin:g} = {expected:.2f}%，文中写 {percent:g}%"
                    )
    return issues


def _check_sources(paper_dir: Path, text: str, filename: str) -> list[str]:
    """text 必须是原文（含注释），否则 frozen-source 会被注释剥离吃掉。

    只允许指向工作区（论文/ 的上级目录）以内的文件：防止用戳把读取范围引到工作区外。
    """
    issues: list[str] = []
    roots = [paper_dir, paper_dir.parent]
    workspace = paper_dir.parent.resolve()
    for match in _SOURCE_STAMP.finditer(text):
        raw_path, digest = match.group(1).strip(), match.group(2).lower()
        line = _line_of(text, match.start())
        target = None
        for root in roots:
            candidate = (root / raw_path).resolve()
            if candidate.is_file():
                target = candidate
                break
        if target is None:
            issues.append(f"{filename}:{line} frozen-source 指向的文件不存在: {raw_path}")
            continue
        if workspace not in target.parents and target != workspace:
            issues.append(f"{filename}:{line} frozen-source 路径越出工作区，拒绝校验: {raw_path}")
            continue
        actual = hashlib.sha256(target.read_bytes()).hexdigest()
        if actual != digest:
            issues.append(
                f"{filename}:{line} 源文件已更新但本段未重新生成（sha256 不匹配）: {raw_path}"
            )
    return issues


def _check_quotes(text: str, filename: str, minimum: int) -> list[str]:
    """text 必须是原文：溯源戳写在注释里，剥注释后就看不到。"""
    issues: list[str] = []
    for match in _QUOTE_BLOCK.finditer(text):
        body = match.group(1)
        rich = _RICH_NUMBER.findall(body)
        if len(rich) < minimum:
            continue
        line = _line_of(text, match.start())
        # 溯源戳允许写在 \begin{quote} 前 5 行内，或块内首行
        prefix = text[: match.start()].splitlines()[-5:]
        if any("frozen-source" in item for item in prefix) or "frozen-source" in body:
            continue
        issues.append(
            f"{filename}:{line} 引文含 {len(rich)} 个数字但未声明 frozen-source（手抄易与生成文件分叉）"
        )
    return issues


def _flatten_numbers(node: Any, prefix: str, out: dict[str, float]) -> None:
    """把冻结数字 JSON 摊平成 ``cd_opt -> 0.281``。

    兼容两种格式：B 题模板的扁平数值 ``{"cd_opt": 0.281}``，以及
    ``key -> {value, unit, where}``；遇到带 ``value`` 的对象时把值归到父键。
    """
    if isinstance(node, bool):
        return
    if isinstance(node, (int, float)):
        out[prefix] = float(node)
        return
    if isinstance(node, dict):
        value = node.get("value")
        if isinstance(value, (int, float)):
            if prefix:
                out[prefix] = float(value)
            return
        if isinstance(value, str) and _CLAIM_NUMBER.fullmatch(value.strip()):
            if prefix:
                out[prefix] = float(value.strip().replace(",", ""))
            return
        for key, child in node.items():
            _flatten_numbers(child, f"{prefix}.{key}" if prefix else str(key), out)
        return
    if isinstance(node, str):
        text = node.strip()
        if _CLAIM_NUMBER.fullmatch(text):
            if prefix:
                out[prefix] = float(text.replace(",", ""))


# 表格里"不算数据"的数字：上下标指数、引用/标签/图片选项、占位符、列格式说明
_NON_DATA_NUMBER = re.compile(
    r"[\^_]\{[^}]*\}|[\^_][A-Za-z0-9]"
    r"|\\(?:ref|eqref|cite|label|includegraphics|input|lstinputlisting)(?:\[[^\]]*\])?\{[^}]*\}"
    r"|\\ph\{[^}]*\}"
    r"|\\begin\{tabular\}\{(?:[^{}]|\{[^{}]*\})*\}"
)


def _count_table_numbers(body: str) -> int:
    return len(_CLAIM_NUMBER.findall(_NON_DATA_NUMBER.sub(" ", body)))


def _check_table_stamps(text: str, filename: str, minimum: int) -> list[str]:
    """数字表格必须声明来源：要么 frozen-source + sha256，要么显式 manual。

    戳可以写在 \\begin{table} 之前 8 行内，也可以写在表体内部（注释行）；
    计数用剥注释后的表体并剔除上下标/引用等非数据数字，找戳用原文。
    """
    issues: list[str] = []
    for match in _TABLE_BLOCK.finditer(text):
        raw_body = match.group(1)
        count = _count_table_numbers(_clean(raw_body))
        if count < minimum:
            continue
        line = _line_of(text, match.start())
        prefix = text[: match.start()].splitlines()[-8:]
        has_hash = any(_SOURCE_STAMP.search(item) for item in prefix) or _SOURCE_STAMP.search(raw_body)
        has_manual = any(_MANUAL_STAMP.search(item) for item in prefix) or _MANUAL_STAMP.search(raw_body)
        if not (has_hash or has_manual):
            issues.append(
                f"{filename}:{line} 表格含 {count} 个数字但未声明 frozen-source（重算后易残留旧行）"
            )
    return issues


def _claim_columns(header: list[str]) -> tuple[int, int]:
    """找 claim 表的"文中数字"列和"冻结键"列；兼容中英文表头。

    不能只按"文中"前缀取第一列：`文中位置,文中数字,冻结键` 这种表头会把
    "第3段" 当成文中数字，把 3 与 cd_opt 比对造成假冲突。含"数字"且不含
    位置/说明/来源的列优先。
    """
    label_idx = -1
    key_idx = -1
    skip_words = ("位置", "说明", "章节", "来源", "备注")
    for index, cell in enumerate(header):
        name = cell.strip()
        if label_idx < 0 and "数字" in name and not any(w in name for w in skip_words):
            label_idx = index
    for index, cell in enumerate(header):
        name = cell.strip()
        low = name.lower()
        if key_idx < 0 and ("冻结" in name or name.endswith("键") or low == "key"):
            key_idx = index
    if label_idx < 0:
        for index, cell in enumerate(header):
            name = cell.strip()
            low = name.lower()
            if any(w in name for w in skip_words):
                continue
            if "文中" in name or "信中" in name or "claim" in low:
                label_idx = index
                break
    if key_idx < 0:
        for index, cell in enumerate(header):
            name = cell.strip()
            low = name.lower()
            if index != label_idx and ("键" in name or "key" in low or "来源" in name):
                key_idx = index
                break
    if label_idx < 0:
        label_idx = 0
    if key_idx < 0 or key_idx == label_idx:
        key_idx = next(i for i in range(len(header)) if i != label_idx) if len(header) > 1 else 1
    return label_idx, key_idx


def _claim_roots(paper_dir: Path, workspace: Path | None) -> list[Path]:
    """claim/冻结数字只在 求解/ 与 论文/ 内找。

    绝不 rglob 整个 workspace：论文放在 %TEMP%/共享目录时，会把机器上残留的
    别人的 letter_claims.csv + 冻结数字.json 当本项目产物（Windows 复核实测）。
    """
    roots: list[Path] = []
    base = workspace or paper_dir.parent
    solve = base / "求解"
    if solve.is_dir():
        roots.append(solve)
    if paper_dir.is_dir():
        roots.append(paper_dir)
    seen, out = set(), []
    for root in roots:
        rp = root.resolve()
        if rp not in seen:
            seen.add(rp)
            out.append(root)
    return out


def _check_claims(paper_dir: Path, thresholds: dict[str, Any] | None,
                  workspace: Path | None = None) -> list[str]:
    """claim 映射表的数值必须与冻结值一致（正文印旧数、产物是新数）。"""
    roots = _claim_roots(paper_dir, workspace)
    frozen: dict[str, float] = {}
    for root in roots:
        for path in sorted(root.rglob("冻结数字.json")):
            try:
                payload = json.loads(_read_text(path))
            except (OSError, ValueError):
                continue
            _flatten_numbers(payload, "", frozen)
    if not frozen:
        return []

    configured = _threshold(thresholds, "claimFiles", _DEFAULT_CLAIM_NAMES)
    allowed_names = {str(name) for name in configured} if isinstance(configured, (list, tuple, set)) else set(_DEFAULT_CLAIM_NAMES)

    issues: list[str] = []
    claim_paths: list[Path] = []
    for root in roots:
        claim_paths.extend(sorted(root.rglob("*.csv")))
    for path in sorted(set(claim_paths)):
        if path.name not in allowed_names:
            continue
        try:
            rows = list(csv.reader(_read_text(path).splitlines()))
        except OSError:
            continue
        if not rows:
            continue
        label_idx, key_idx = _claim_columns(rows[0])
        for row in rows[1:]:
            if len(row) <= max(label_idx, key_idx):
                continue
            # 模板自带的示例行不参与校验，避免用户替换冻结数字后被样板卡住
            if any("示例" in cell or "sample" in cell.lower() for cell in row):
                continue
            label, key = row[label_idx].strip(), row[key_idx].strip()
            literals = _CLAIM_NUMBER.findall(label)
            if not literals or not key:
                continue
            expected = frozen.get(key)
            if expected is None:
                issues.append(f"{path.name} 冻结键不存在: {key}")
                continue
            literal = literals[0]   # "文中数字"只填一个数；带单位写 0.281 m 而不是 17.8% (0.281)
            decimals = len(literal.split(".")[1]) if "." in literal else 0
            if abs(round(expected, decimals) - float(literal.replace(",", ""))) > 1e-9:
                issues.append(f"{path.name} 「{label}」与 {key}={expected} 不符")
    return issues


def check_consistency(
    paper_dir: Path,
    thresholds: dict[str, Any] | None = None,
    workspace: Path | None = None,
) -> dict[str, Any]:
    """跑六个判据，返回 ``{"id": "consistency", "status", "detail"}``。"""
    files = _iter_tex_files(paper_dir)
    if not files:
        return {"id": "consistency", "status": "N/A", "detail": "无 论文.tex"}

    maximum = float(_threshold(thresholds, "absoluteMaxPercent", 95))
    tolerance = float(_threshold(thresholds, "arithmeticTolerancePct", 0.5))
    abs_floor = float(_threshold(thresholds, "arithmeticAbsFloor", 0.001))
    quote_minimum = int(_threshold(thresholds, "quoteNumberThreshold", 3))
    table_minimum = int(_threshold(thresholds, "tableStampMinNumbers", 12))

    issues: list[str] = []
    for path in files:
        raw = _read_text(path)
        text = _normalize(_clean(raw))
        issues += _check_absolute(text, path.name, maximum)
        issues += _check_arithmetic(text, path.name, tolerance, abs_floor)
        issues += _check_sources(paper_dir, raw, path.name)
        issues += _check_quotes(raw, path.name, quote_minimum)
        issues += _check_table_stamps(raw, path.name, table_minimum)
    issues += _check_claims(paper_dir, thresholds, workspace)

    status = "FAIL" if issues else "PASS"
    detail = f"跨位置一致性 {len(issues)} 处冲突" if issues else "绝对化措辞/区间算术/生成物溯源/引文/表格/claim 六类均未命中"
    if issues:
        detail += ": " + "; ".join(issues[:3])
        if len(issues) > 3:
            detail += f" …(+{len(issues) - 3})"
    return {"id": "consistency", "status": status, "detail": detail}
