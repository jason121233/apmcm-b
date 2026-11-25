#!/usr/bin/env python3
"""apmcm-b :: ai_taste.py

论文文风体检（不判内容对错，只判"像不像模板套话"）：AI 套话词表、句首连接词堆叠、
句式/整句重复、段落过于均匀。按主导语言选规则（中文 ≥200 字且 1 字≈3 词折算后
仍多于英文词数才判中文），可用 --language 强制；两者都不足才 SKIP（正文过短）。

用法：
  python ai_taste.py 论文/论文.tex
  python ai_taste.py --dir 论文 --json
  python ai_taste.py --dir 论文 --language en
退出码：0 PASS / 1 FAIL（score < minScore）/ 2 输入错误 / 3 SKIP（正文过短）
阈值：../values/thresholds.json 的 aiTaste 节（缺省用内置默认值）。
"""
from __future__ import annotations

import argparse
import json
import re
import statistics
import sys
from pathlib import Path

DEFAULT = {
    "minScore": 80,
    "zhMinChars": 200,
    "enMinWords": 200,
    "phrasePenaltyEn": 6,
    "phrasePenaltyZh": 4,
    "phraseCap": 60,
    "connectorFree": 8,
    "connectorPenalty": 2,
    "connectorCap": 20,
    "repeatCap": 45,
    "paragraphPenalty": 10,
    "language": "auto",
    "zhCharToWordRatio": 2,
    "enParagraphMinWords": 25,
    "enParagraphStd": 15,
    "zhParagraphMinChars": 80,
    "zhParagraphStd": 50,
}

# 英文 AI/PR 套话：只收"正经论文里很少用"的，刻意不收 robust / holistic / leverage
EN_PHRASES = [
    "delve into",
    "it is important to note",
    "it is worth noting",
    "a testament to",
    "plays a crucial role",
    "plays a vital role",
    "ever-evolving landscape",
    "in the realm of",
    "navigating the complexities",
    "unlock the potential",
    "unleash the potential",
    "game-changer",
    "seamless integration",
    "pivotal role",
    "a myriad of",
    "underscores the importance",
    "comprehensive understanding",
    "serves as a bridge",
    "in today's rapidly evolving",
    "at the forefront of",
    "a double-edged sword",
    "boasts a wide range",
    "holds great promise",
    "ushers in a new era",
]

ZH_PHRASES = [
    "赋能", "抓手", "底层逻辑", "范式转变", "生态位", "闭环", "助力", "保驾护航",
    "行稳致远", "深度融合", "多维度", "全方位", "极大提升", "具有重要意义",
    "不可忽视", "至关重要", "重中之重", "顶层设计", "组合拳", "高质量发展",
]

EN_CONNECTORS = {
    "moreover", "furthermore", "additionally", "however", "therefore", "thus",
    "consequently", "overall", "notably", "importantly", "specifically",
    "first", "second", "third", "finally",
}
EN_MULTI_CONNECTORS = ("in addition", "in conclusion", "to sum up")

ZH_CONNECTORS = ("此外", "同时", "然而", "因此", "综上", "首先", "其次", "再次", "最后", "值得注意的是")

_CJK = re.compile(r"[\u4e00-\u9fff]")
_EN_WORD = re.compile(r"[A-Za-z][A-Za-z'\-]*")
_MATH = re.compile(r"\$\$.*?\$\$|\$.*?\$|\\\[.*?\\\]|\\\(.*?\\\)", re.S)
_COMMENT = re.compile(r"(?<!\\)%.*$", re.M)
_DROP_CMD = re.compile(
    r"\\(?:cite|citep|citet|ref|eqref|label|input|include|usepackage|documentclass|"
    r"bibliography|bibliographystyle|includegraphics|hspace|vspace|setlength|"
    r"newcommand|renewcommand|pagestyle|thispagestyle|SI|num)\*?(?:\[[^\]]*\])?\{[^}]*\}"
)
_KEEP_ARG = re.compile(
    r"\\(?:section|subsection|subsubsection|caption|textbf|textit|emph|text|"
    r"mathrm|operatorname|mbox|underline)\*?(?:\[[^\]]*\])?\{([^{}]*)\}"
)
_HEADING = re.compile(r"\\(?:section|subsection|subsubsection|paragraph)\*?(?:\[[^\]]*\])?\{[^{}]*\}")
_GENERIC_CMD = re.compile(r"\\[A-Za-z@]+\*?")
_ABBREV = re.compile(r"\b(Fig|Eq|Ref|Tab|Sec|No|approx|vs|al|e\.g|i\.e)\.")


def _read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    else:
        text = raw.decode("utf-8", errors="replace")
    return text.replace("\r\n", "\n").replace("\r", "\n")


def strip_tex(text: str) -> str:
    """去注释/数学/版式命令，只留可读正文；段与段之间保留空行。"""
    text = _COMMENT.sub("", text)
    text = _MATH.sub(" ", text)
    text = _DROP_CMD.sub(" ", text)
    for _ in range(2):                      # 处理一层嵌套的 \textbf{\emph{x}}
        text = _KEEP_ARG.sub(r"\1", text)
    text = _HEADING.sub("\n\n", text)
    text = text.replace("\\par", "\n\n").replace("\\\\", "\n")
    text = text.replace("~", " ").replace("\\%", "%").replace("\\&", "&")
    text = _GENERIC_CMD.sub(" ", text)
    text = text.replace("{", " ").replace("}", " ")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r" ?\n ?", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def _paragraphs(prose: str) -> list[str]:
    blocks = re.split(r"\n\s*\n", prose)
    return [b.strip().replace("\n", " ") for b in blocks if b.strip()]


def _en_sentences(prose: str) -> list[str]:
    protected = _ABBREV.sub(lambda m: m.group(0).replace(".", "\u00a7"), prose)
    parts = re.split(r"(?<=[.!?])\s+", protected.replace("\n", " "))
    return [p.replace("\u00a7", ".").strip() for p in parts if p.strip()]


def _zh_sentences(prose: str) -> list[str]:
    parts = re.split(r"(?<=[。！？])", prose.replace("\n", " "))
    return [p.strip() for p in parts if p.strip()]


def _en_words(text: str) -> int:
    return len(_EN_WORD.findall(text))


def _deduct(label: str, points: float, detail: str) -> dict:
    return {"label": label, "points": round(points, 1), "detail": detail}


def _analyze_en(prose: str, cfg: dict) -> tuple[list[dict], dict]:
    low = prose.lower()
    paras = _paragraphs(prose)
    sents = _en_sentences(prose)
    out: list[dict] = []

    hits = [(p, low.count(p)) for p in EN_PHRASES]
    hits = [(p, n) for p, n in hits if n]
    total_hits = sum(n for _, n in hits)
    if total_hits:
        pts = min(cfg["phraseCap"], total_hits * cfg["phrasePenaltyEn"])
        sample = "、".join(f"{p}×{n}" for p, n in hits[:3])
        out.append(_deduct("AI 套话", pts, f"{total_hits} 处（{sample}）"))

    starts = 0
    for s in sents:
        head = s.lstrip("\"'“”(").lower()
        word = (_EN_WORD.match(head) or [None])[0]
        if (word and word in EN_CONNECTORS) or any(head.startswith(m) for m in EN_MULTI_CONNECTORS):
            starts += 1
    excess = max(0, starts - cfg["connectorFree"])
    if excess:
        out.append(_deduct("句首连接词", min(cfg["connectorCap"], excess * cfg["connectorPenalty"]),
                          f"{starts} 次（超出免罚 {cfg['connectorFree']} 次的 {excess} 次）"))

    prefixes: dict[str, int] = {}
    whole: dict[str, int] = {}
    for s in sents:
        words = _EN_WORD.findall(s.lower())
        if len(words) >= 4:
            key = " ".join(words[:4])
            prefixes[key] = prefixes.get(key, 0) + 1
        norm = re.sub(r"[^a-z0-9 ]", "", s.lower()).strip()
        if len(norm) >= 40:
            whole[norm] = whole.get(norm, 0) + 1
    rep_prefix = sum(1 for n in prefixes.values() if n >= 3)
    rep_whole = sum(1 for n in whole.values() if n >= 2)
    if rep_prefix or rep_whole:
        pts = min(cfg["repeatCap"], rep_prefix * 3 + rep_whole * 6)
        out.append(_deduct("句式重复", pts,
                          f"句首 4 词重复 {rep_prefix} 组、整句重复 {rep_whole} 组"))

    word_counts = [w for w in (_en_words(p) for p in paras) if w >= cfg["enParagraphMinWords"]]
    if len(word_counts) >= 3 and statistics.pstdev(word_counts) < cfg["enParagraphStd"]:
        out.append(_deduct("段落过于均匀",
                          cfg["paragraphPenalty"],
                          f"{len(word_counts)} 段均 ≥{cfg['enParagraphMinWords']} 词，"
                          f"词数标准差 {statistics.pstdev(word_counts):.1f} < {cfg['enParagraphStd']}"))
    return out, {"paragraphs": len(paras), "sentences": len(sents)}


def _analyze_zh(prose: str, cfg: dict) -> tuple[list[dict], dict]:
    paras = _paragraphs(prose)
    sents = _zh_sentences(prose)
    out: list[dict] = []

    hits = [(p, prose.count(p)) for p in ZH_PHRASES]
    hits = [(p, n) for p, n in hits if n]
    total = sum(n for _, n in hits)
    if total:
        pts = min(cfg["phraseCap"], total * cfg["phrasePenaltyZh"])
        sample = "、".join(f"{p}×{n}" for p, n in hits[:3])
        out.append(_deduct("AI 套话", pts, f"{total} 处（{sample}）"))

    starts = sum(1 for s in sents if s.startswith(ZH_CONNECTORS))
    excess = max(0, starts - cfg["connectorFree"])
    if excess:
        out.append(_deduct("句首连接词", min(cfg["connectorCap"], excess * cfg["connectorPenalty"]),
                          f"{starts} 次（超出免罚 {cfg['connectorFree']} 次的 {excess} 次）"))

    prefixes: dict[str, int] = {}
    whole: dict[str, int] = {}
    for s in sents:
        clean = re.sub(r"[^\u4e00-\u9fff]", "", s)
        if len(clean) >= 8:
            prefixes[clean[:6]] = prefixes.get(clean[:6], 0) + 1
        if len(clean) >= 20:
            whole[clean] = whole.get(clean, 0) + 1
    rep_prefix = sum(1 for n in prefixes.values() if n >= 3)
    rep_whole = sum(1 for n in whole.values() if n >= 2)
    if rep_prefix or rep_whole:
        pts = min(cfg["repeatCap"], rep_prefix * 3 + rep_whole * 6)
        out.append(_deduct("句式重复", pts,
                          f"句首 6 字重复 {rep_prefix} 组、整句重复 {rep_whole} 组"))

    chars = [len(_CJK.findall(p)) for p in paras]
    chars = [n for n in chars if n >= cfg["zhParagraphMinChars"]]
    if len(chars) >= 3 and statistics.pstdev(chars) < cfg["zhParagraphStd"]:
        out.append(_deduct("段落过于均匀", cfg["paragraphPenalty"],
                          f"{len(chars)} 段均 ≥{cfg['zhParagraphMinChars']} 字，"
                          f"字数标准差 {statistics.pstdev(chars):.1f} < {cfg['zhParagraphStd']}"))
    return out, {"paragraphs": len(paras), "sentences": len(sents)}


def _pick_language(zh_chars: int, en_words: int, conf: dict) -> tuple[str | None, str]:
    """选语言：auto 按主导语言（中文按 zhCharToWordRatio 折算后仍占优才判中文），可强制 zh/en。

    只看"中文 ≥200 字"会把一篇 5000 词英文论文整体判成中文：中文词表在英文正文
    上一条不命中 → 100 分假绿。强制语言同样受 200 字/词下限约束，避免用 20 个
    汉字把英文论文"洗"成中文 PASS。

    折算系数默认 2 而不是 3：1 个汉字的信息量约等于 1–2 个英文词；用 3 会让
    "500 词英文 + 230 字中文图注"（690 > 500）反而判中文，正是要修的假绿。
    """
    zh_min, en_min = conf["zhMinChars"], conf["enMinWords"]
    ratio = float(conf.get("zhCharToWordRatio", 2) or 2)
    mode = str(conf.get("language", "auto")).lower()
    if mode == "zh":
        if zh_chars < zh_min:
            return None, f"强制中文，但正文只有 {zh_chars} 字（<{zh_min}），不判定"
        return "zh", "强制中文"
    if mode == "en":
        if en_words < en_min:
            return None, f"强制英文，但正文只有 {en_words} 词（<{en_min}），不判定"
        return "en", "强制英文"
    zh_ok, en_ok = zh_chars >= zh_min, en_words >= en_min
    if zh_ok and en_ok:
        if zh_chars * ratio > en_words:
            return "zh", f"按主导语言判为中文（{zh_chars} 字 ×{ratio:g} > 英文 {en_words} 词）"
        return "en", f"按主导语言判为英文（中文 {zh_chars} 字 ×{ratio:g} ≤ 英文 {en_words} 词）"
    if zh_ok:
        return "zh", ""
    if en_ok:
        return "en", ""
    return None, (f"正文过短（中文 {zh_chars} 字 / 英文 {en_words} 词，"
                  f"未达 {zh_min} 字或 {en_min} 词），不判定")


def analyze(text: str, cfg: dict | None = None) -> dict:
    conf = dict(DEFAULT)
    if cfg:
        conf.update({k: v for k, v in cfg.items() if k in DEFAULT})
    prose = strip_tex(text)
    zh_chars = len(_CJK.findall(prose))
    en_words = _en_words(prose)

    lang, note = _pick_language(zh_chars, en_words, conf)
    if lang is None:
        return {
            "id": "aiTaste", "status": "SKIP", "lang": "none", "score": None,
            "size": {"zh_chars": zh_chars, "en_words": en_words},
            "issues": [], "detail": note,
        }
    if lang == "zh":
        size = f"{zh_chars} 字"
        deductions, meta = _analyze_zh(prose, conf)
    else:
        size = f"{en_words} 词"
        deductions, meta = _analyze_en(prose, conf)

    score = max(0, round(100 - sum(d["points"] for d in deductions)))
    status = "PASS" if score >= conf["minScore"] else "FAIL"
    issues = [f"{d['label']} −{d['points']:g}（{d['detail']}）" for d in deductions]
    detail = f"score {score} / 阈值 {conf['minScore']:g}；{lang} 正文 {size}，{len(deductions)} 类扣分"
    if note:
        detail += f"；{note}"
    return {
        "id": "aiTaste", "status": status, "lang": lang, "score": score,
        "size": {"zh_chars": zh_chars, "en_words": en_words},
        "meta": meta, "deductions": deductions, "issues": issues, "detail": detail,
    }


def analyze_files(paths: list[Path], cfg: dict | None = None) -> dict:
    texts = [_read_text(p) for p in paths]
    return analyze("\n\n".join(texts), cfg)


def _collect_dir(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    try:
        from verify_b import collect_paper_tex   # 与门禁用同一个文件集
        return collect_paper_tex(directory)
    except Exception:
        return sorted(directory.glob("*.tex"))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="APMCM B 论文文风体检")
    ap.add_argument("files", nargs="*", help="论文 .tex 文件（可多个）")
    ap.add_argument("--dir", default=None, help="论文目录（与文件列表二选一）")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--min-score", type=float, default=None)
    ap.add_argument("--language", choices=["auto", "zh", "en"], default=None,
                    help="强制语言（仍受 200 字/词下限约束）；默认 auto 按主导语言判定")
    args = ap.parse_args(argv)

    if args.dir and args.files:
        print("[ERROR] --dir 与文件列表不能同时给（避免误判分析范围）", file=sys.stderr)
        return 2
    if not args.dir and not args.files:
        print("[ERROR] 需要 --dir 或至少一个 .tex 文件", file=sys.stderr)
        return 2

    if args.dir:
        paths = _collect_dir(Path(args.dir))
        if not paths:
            print(f"[ERROR] {args.dir} 下没有可分析的 .tex", file=sys.stderr)
            return 2
    else:
        paths = [Path(p) for p in args.files]
        missing = [str(p) for p in paths if not p.is_file()]
        if missing:
            print(f"[ERROR] 文件不存在: {', '.join(missing)}", file=sys.stderr)
            return 2

    cfg: dict = {}
    if args.min_score is not None:
        cfg["minScore"] = args.min_score
    if args.language:
        cfg["language"] = args.language
    result = analyze_files(paths, cfg or None)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"[{result['status']}] {result['detail']}")
        for issue in result["issues"]:
            print(f"  - {issue}")
    return {"PASS": 0, "FAIL": 1, "SKIP": 3}[result["status"]]


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
