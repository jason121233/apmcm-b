#!/usr/bin/env python3
"""apmcm-b 包自检：文件齐全 / 版本一致 / 编号连续 / 文档引用可落位 / 脚本可编译。

用法：
  python scripts/validate_skill.py            # 人类可读
  python scripts/validate_skill.py --json     # 机器可读
退出码：0 全过 / 1 有失败 / 2 技能根目录错误。
"""
from __future__ import annotations

import argparse
import json
import py_compile
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

REQUIRED_FILES = [
    "SKILL.md", "README.md", "CHANGELOG.md",
    "values/thresholds.json",
    "scripts/verify_b.py", "scripts/consistency.py", "scripts/freeze_stamp.py",
    "scripts/tmm.py", "scripts/gci.py", "scripts/thermal_network.py",
    "scripts/pareto_tools.py", "scripts/validate_skill.py", "scripts/ai_taste.py",
    "scripts/tests/test_consistency.py", "scripts/tests/test_gates.py",
    "scripts/tests/test_ai_taste.py",
    "templates/求解/冻结数字.json", "templates/求解/参数来源表.csv",
    "templates/求解/符号与单位表.md", "templates/求解/数据核检.md",
    "templates/求解/降级声明.md", "templates/求解/进度.md",
    "templates/求解/claim映射表.csv", "templates/求解/数据参数映射.csv",
    "templates/求解/运行说明.md", "templates/求解/requirements.txt",
    "templates/求解/验证/回测.csv", "templates/求解/验证/模型对比.csv",
    "templates/求解/验证/误差与区间.csv", "templates/求解/验证/守恒校核.csv",
    "templates/求解/验证/网格无关性.csv",
    "templates/求解/优化/初值与算法.csv", "templates/求解/优化/Pareto.csv",
    "templates/求解/模型推导/框架设计.md", "templates/求解/模型推导/问题X_数学推导.md",
    "templates/论文/论文_en.tex", "templates/论文/论文_zh.tex", "templates/论文/README.md",
    "templates/审稿/评分卡.md",
]


def read_text(path: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "gb18030", "gbk"):
        try:
            return path.read_text(encoding=enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return path.read_text(encoding="utf-8", errors="replace")


def frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"---\s*\n(.*?)\n---\s*\n", text, flags=re.S)
    out: dict[str, str] = {}
    if not m:
        return out
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            out[k.strip()] = v.strip()
    return out


def check(root: Path) -> tuple[list[str], list[str]]:
    fails: list[str] = []
    notes: list[str] = []

    for rel in REQUIRED_FILES:
        if not (root / rel).is_file():
            fails.append(f"缺文件: {rel}")

    # 模型库编号连续 B01..Bnn，且不少于 20
    nums = sorted(int(m.group(1)) for p in (root / "模型库").glob("B*.md")
                  if (m := re.match(r"B(\d{2})-", p.name)))
    if not nums:
        fails.append("模型库/ 下没有 B01- 开头的文件")
    else:
        if nums != list(range(1, len(nums) + 1)):
            fails.append(f"模型库编号不连续: {nums[:5]}…{nums[-3:]}")
        if len(nums) < 20:
            fails.append(f"模型库只有 {len(nums)} 篇（应 ≥20）")
        else:
            notes.append(f"模型库 {len(nums)} 篇，编号连续 B01–B{len(nums):02d}")

    # 版本载体一致：SKILL frontmatter == thresholds.json == CHANGELOG 最新条目
    skill = frontmatter(read_text(root / "SKILL.md"))
    version = skill.get("version", "")
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        fails.append(f"SKILL.md frontmatter version 缺失或非法: {version!r}")
    try:
        thr = json.loads(read_text(root / "values/thresholds.json"))
        thr_version = str(thr.get("version", ""))
    except json.JSONDecodeError as exc:
        fails.append(f"thresholds.json 无法解析: {exc}")
        thr_version = ""
    if version and thr_version != version:
        fails.append(f"版本不一致: SKILL={version} / thresholds={thr_version}")
    changelog = read_text(root / "CHANGELOG.md")
    if version and not re.search(rf"^##\s*{re.escape(version)}\b", changelog, flags=re.M):
        fails.append(f"CHANGELOG.md 缺 `## {version}` 条目")
    if version and thr_version == version:
        notes.append(f"版本载体一致: {version}")

    # SKILL 里引用的脚本必须存在
    for name in sorted(set(re.findall(r"`([A-Za-z_][A-Za-z0-9_]*\.py)`", read_text(root / "SKILL.md")))):
        if name in ("verify_b.py", "consistency.py", "freeze_stamp.py", "tmm.py",
                    "gci.py", "thermal_network.py", "pareto_tools.py", "validate_skill.py",
                    "ai_taste.py"):
            if not (root / "scripts" / name).is_file():
                fails.append(f"SKILL 引用的脚本不存在: scripts/{name}")
        elif (root / "templates" / "求解" / name).exists():
            continue
        else:
            notes.append(f"SKILL 提到的 {name} 不是随包脚本（可能是示例文件），未强制检查")

    # 脚本可编译
    for py in sorted((root / "scripts").rglob("*.py")):
        if "__pycache__" in py.parts:
            continue
        try:
            py_compile.compile(str(py), doraise=True)
        except py_compile.PyCompileError as exc:
            fails.append(f"py_compile 失败: {py.relative_to(root)}: {str(exc).splitlines()[0][:120]}")

    # 文档里 $SKILL_ROOT/... 引用要能落位
    refs = set()
    for doc in ("SKILL.md", "README.md"):
        refs |= set(re.findall(r"\$SKILL_ROOT/([\w./\-\u4e00-\u9fff]+)", read_text(root / doc)))
    for ref in sorted(refs):
        if not (root / ref).exists():
            fails.append(f"文档引用不存在: $SKILL_ROOT/{ref}")

    if not (root / ".gitattributes").is_file():
        fails.append("缺 .gitattributes（跨平台换行归一化）")

    return fails, notes


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="apmcm-b package self-check")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    root = Path(args.root).resolve()
    if not (root / "SKILL.md").is_file():
        print(f"[ERROR] not a skill root: {root}", file=sys.stderr)
        return 2

    fails, notes = check(root)
    payload = {"root": str(root), "ok": not fails, "fails": fails, "notes": notes}
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        for note in notes:
            print(f"[OK] {note}")
        for item in fails:
            print(f"[FAIL] {item}")
        print(f"summary: {len(notes)} ok, {len(fails)} fail")
    return 0 if not fails else 1


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    raise SystemExit(main())
